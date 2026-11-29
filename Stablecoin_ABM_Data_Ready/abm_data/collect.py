"""Giai đoạn 1: thu thập dữ liệu QUAN SÁT 30 ngày. Không điền, không suy diễn.
Mỗi bước độc lập, có cache theo chunk (chạy lại sẽ tiếp tục), lỗi được ghi vào manifest thay vì làm sập chương trình."""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import json
import re
import statistics
import time
from pathlib import Path

import numpy as np
import pandas as pd

from stablecoin_probe import config as pcfg
from stablecoin_probe.checks import pcall, try_uint, try_uint_addr, uint
from stablecoin_probe.core import (KNOWN_NON_POOL_TOPICS, Http, RawStore, Rpc, RpcError, RpcTransportError,
                                   build_event_catalog, decode_log, decode_string, iso, topic0)
from . import settings as S
from .normalize import normalise_curve_trades
from .stableswap import get_dy as _formula_dy
from .validate import crosscheck_sets, formula_check
from .grid import make_grid

BPD = pcfg.BLOCKS_PER_DAY
CATALOG = build_event_catalog()
TRANSFER_T0 = topic0("Transfer(address,address,uint256)")
SYM_BY_ADDR = {v["address"]: k for k, v in pcfg.TOKENS.items()}


class Skip(Exception):
    """Bước bị bỏ qua vì bước phụ thuộc chưa đạt (không phải lỗi của chính bước đó)."""


class Manifest:
    def __init__(self, path):
        self.path = Path(path)
        self.d = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
        for k in ("steps", "ranges", "notes", "pools", "selected", "endpoints"):
            self.d.setdefault(k, {} if k != "notes" else [])

    def save(self):
        self.path.write_text(json.dumps(self.d, ensure_ascii=False, indent=1, default=str), "utf-8")

    def step(self, name, status, **kw):
        self.d["steps"][name] = dict(status=status, at=iso(time.time()), **kw)
        self.save()

    def reset_ranges(self, key):
        self.d["ranges"][key] = []

    def add_range(self, key, lo, hi, status):
        self.d["ranges"].setdefault(key, []).append([int(lo), int(hi), status])

    def note(self, text):
        self.d["notes"].append(text)


def _pad(addr):
    return "0x" + addr.lower().replace("0x", "").rjust(64, "0")


def _write_gz(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(obj, f)


def _read_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


class Collector:
    def __init__(self, out, days, rpcs, http, store, man: Manifest, ts_mode="interp", transfers="auto",
                 skip_coingecko=False, usdc_usdt_pool=None, start_ts=None, end_ts=None):
        self.out, self.days, self.rpcs, self.http, self.store, self.man = Path(out), days, rpcs, http, store, man
        self.ts_mode, self.transfers_policy, self.skip_cg = ts_mode, transfers, skip_coingecko
        self.out.mkdir(parents=True, exist_ok=True)
        self.grid = make_grid(days, start_ts=start_ts, end_ts=end_ts)
        self.rpc_main = self.rpc_logs = self.rpc_state = None
        self.pools = {}
        self.usdc_usdt = (usdc_usdt_pool or S.DEFAULT_USDC_USDT_POOL).lower()
        self.man.d["grid"] = dict(start=iso(self.grid[0]), end=iso(self.grid[-1]), hours=len(self.grid))

    # ------------------------------------------------------------------ chạy từng bước, cô lập lỗi
    ONLY_OK = ("prices", "gas", "swap_gas_sample", "liquidity_api")   # các bước không cần head/neo mới

    def run(self, only=None):
        if only:
            bad = [x for x in only if x not in self.ONLY_OK]
            if bad:
                raise SystemExit(f"--only chỉ hỗ trợ: {', '.join(self.ONLY_OK)} (không hỗ trợ {bad})")
            pj = self.out / "pools.json"
            if pj.exists():   # dùng lại pool + neo đã thu thập, KHÔNG neo lại (tránh lệch với Transfer logs)
                self.pools = json.loads(pj.read_text("utf-8"))
                self.man.d["pools"] = {**self.man.d.get("pools", {}), **self.pools}
        for name, fn in [("select_endpoints", self.select_endpoints), ("pools_and_anchor", self.pools_and_anchor),
                         ("block_map", self.block_map), ("prices", self.prices), ("gas", self.gas),
                         ("state", self.state), ("events", self.events), ("liquidity_api", self.liquidity_api),
                         ("transfers", self.transfers),
                         ("swap_gas_sample", self.swap_gas_sample)]:
            if only and name not in ("select_endpoints", *only):
                continue
            t0 = time.time()
            self.man.d["steps"].pop(name, None)
            print(f"[collect] {name} ...", flush=True)
            try:
                fn()
                if name not in self.man.d["steps"]:
                    self.man.step(name, "ok", seconds=round(time.time() - t0, 1))
            except Skip as e:
                self.man.step(name, "skipped", reason=str(e))
                print(f"[collect] {name} BỎ QUA: {e}", flush=True)
            except Exception as e:  # ghi nhận, không dừng toàn bộ
                self.man.step(name, "error", error=f"{type(e).__name__}: {str(e)[:300]}")
                print(f"[collect] {name} LỖI: {e}", flush=True)

    def _need(self, cond, what):
        if not cond:
            raise Skip(f"thiếu điều kiện tiên quyết: {what}")

    # ------------------------------------------------------------------ 1. chọn endpoint theo NĂNG LỰC thực đo
    def select_endpoints(self):
        probe_pool = pcfg.POOLS["3pool"]["address"]
        caps = []
        for rpc in self.rpcs:
            cap = dict(host=rpc.host, chain_ok=False, fresh=False, header_depth=False, logs_depth=False,
                       state_depth=False, max_logs_span_at_depth=0, errors={})
            try:
                cap["chain_ok"] = int(rpc.call("eth_chainId"), 16) == 1
                head = rpc.get_block("latest")
                cap["fresh"] = time.time() - head["timestamp"] < 180
                old = head["number"] - self.days * BPD
                for key, fn in (("header_depth", lambda: rpc.get_block(old)),
                                ("state_depth", lambda: pcall(rpc, probe_pool, "balances(uint256)", 0, block=old))):
                    try:
                        fn()
                        cap[key] = True
                    except (RpcError, RpcTransportError) as e:
                        cap["errors"][key] = str(e)[:140]
                for span in (10, 50, 100, 1000, 5000):
                    try:
                        rpc.get_logs(probe_pool, None, old, old + span - 1)
                        cap["logs_depth"] = True
                        cap["max_logs_span_at_depth"] = span
                    except (RpcError, RpcTransportError) as e:
                        cap["errors"][f"logs_span_{span}"] = str(e)[:140]
                        break
            except Exception as e:   # một endpoint lạ KHÔNG được làm hỏng việc chọn endpoint của các endpoint còn lại
                cap["errors"]["fatal"] = f"{type(e).__name__}: {str(e)[:200]}"
                if re.search(r"authenticat|api key|unauthor|invalid key|forbidden", str(e), re.I):
                    cap["hint"] = "URL thiếu/sai khoá API (ví dụ Alchemy cần https://eth-mainnet.g.alchemy.com/v2/<KEY>)"
                    self.man.note(f"{rpc.host}: {cap['hint']}")
                    print(f"[collect] CẢNH BÁO {rpc.host}: {cap['hint']}", flush=True)
            caps.append(cap)
        self.man.d["endpoints"] = caps
        ok = [(r, c) for r, c in zip(self.rpcs, caps) if c["chain_ok"] and c["fresh"]]
        if not ok:
            raise RuntimeError("không có RPC nào hoạt động (chain/fresh)")
        self.rpc_ok = [r for r, _ in ok]   # chỉ các endpoint đã qua kiểm tra chain/fresh (không failover sang endpoint hỏng)
        self.rpc_main = next((r for r, c in ok if c["header_depth"]), ok[0][0])
        lg = [(r, c) for r, c in ok if c["logs_depth"]]
        self.rpc_logs = max(lg, key=lambda x: x[1]["max_logs_span_at_depth"])[0] if lg else None
        st = [(r, c) for r, c in ok if c["state_depth"]]
        self.rpc_state = st[0][0] if st else None
        self.man.d["selected"] = dict(main=self.rpc_main.host, logs=self.rpc_logs.host if self.rpc_logs else None,
                                      state_archive=self.rpc_state.host if self.rpc_state else None)
        if not self.rpc_logs:
            self.man.note("Không endpoint nào đọc được logs ở độ sâu 30 ngày → events/transfers từ RPC sẽ thiếu.")
        if not self.rpc_state:
            self.man.note("Không endpoint archive state → reserves theo giờ sẽ phải suy ra từ Transfer logs (nếu có).")

    # ------------------------------------------------------------------ 2. metadata pool + anchor tại head
    def pools_and_anchor(self):
        self._need(self.rpc_main, "RPC khả dụng (select_endpoints)")
        rpc = self.rpc_main
        head = rpc.get_block("latest")
        self.head = head
        specs = {"3pool": dict(address=pcfg.POOLS["3pool"]["address"], expect=["DAI", "USDC", "USDT"]),
                 "usdc_usdt": dict(address=self.usdc_usdt, expect=["USDC", "USDT"])}
        for key, sp in specs.items():
            addr = sp["address"]
            idx = next((t for t in ("uint256", "int128") if try_uint_addr(rpc, addr, f"coins({t})", 0)), None)
            if idx is None:
                self.man.note(f"{key}: không đọc được coins(i) – bỏ qua pool")
                continue
            coins = []
            for i in range(8):
                a = try_uint_addr(rpc, addr, f"coins({idx})", i)
                if not a:
                    break
                coins.append(a)
            syms = [SYM_BY_ADDR.get(a) for a in coins]
            decs = [try_uint(rpc, a, "decimals()") for a in coins]
            if None in syms or sorted(syms) != sorted(sp["expect"]):
                self.man.note(f"{key}: coins {syms} ≠ kỳ vọng {sp['expect']} – bỏ qua pool")
                continue
            bal = [uint(pcall(rpc, addr, f"balances({idx})", i, block=head["number"])) for i in range(len(coins))]
            erc = [uint(pcall(rpc, a, "balanceOf(address)", addr, block=head["number"])) for a in coins]
            lp = try_uint_addr(rpc, addr, "lp_token()") or try_uint_addr(rpc, addr, "token()") or \
                (pcfg.POOLS["3pool"]["lp"] if key == "3pool" else addr)
            pool = dict(key=key, address=addr, idx_type=idx, coins=coins, symbols=syms, decimals=decs, n=len(coins),
                        lp=lp, anchor=dict(block=head["number"], ts=head["timestamp"], balances_raw=bal, erc20_raw=erc,
                                           A=try_uint(rpc, addr, "A()", block=head["number"]),
                                           fee_1e10=try_uint(rpc, addr, "fee()", block=head["number"]),
                                           admin_fee_1e10=try_uint(rpc, addr, "admin_fee()", block=head["number"]),
                                           lp_supply=try_uint(rpc, lp, "totalSupply()", block=head["number"])))
            self.pools[key] = pool
            self._validate_formula(rpc, pool)
            self.man.d["pools"][key] = pool
        (self.out / "pools.json").write_text(json.dumps(self.pools, indent=1), "utf-8")
        self.man.save()

    def _validate_formula(self, rpc, pool):
        an, addr, b = pool["anchor"], pool["address"], pool["anchor"]["block"]

        def onchain(i, j, dx):
            for t in ("int128", "uint256"):
                v = try_uint(rpc, addr, f"get_dy({t},{t},uint256)", i, j, dx, block=b)
                if v:
                    return v
            return None
        rows, summ = formula_check(pool["symbols"], pool["decimals"], an["balances_raw"], float(an["A"] or 0),
                                   (an.get("fee_1e10") or 0) / 1e10, onchain, tol_bps=S.FORMULA_TOL_BPS)
        pool["formula_validation"] = summ
        an["amp_scale"] = summ.get("amp_scale", 1.0)
        pd.DataFrame(rows).assign(pool=pool["key"]).to_csv(self.out / f"formula_validation_{pool['key']}.csv", index=False)
        msg = f"[{pool['key']}] công thức vs get_dy on-chain: {summ}"
        print("[collect] " + msg, flush=True)
        if not summ.get("passed"):
            self.man.note(msg + " → px_/slip_ của pool này gắn nhãn derived_formula_unvalidated")

    # ------------------------------------------------------------------ 3. ánh xạ giờ → block (+ header gas)
    def block_map(self):
        self._need(self.rpc_main, "RPC khả dụng")
        rpc, path = self.rpc_main, self.out / "block_map.csv"
        have = {}
        if path.exists():
            d = pd.read_csv(path)
            have = {int(r.ts): r for r in d.itertuples()}
        rows, hint = [], None
        for ts in self.grid:
            if ts in have:
                r = have[ts]
                rows.append(dict(ts=ts, block=int(r.block), block_ts=int(r.block_ts), base_fee=r.base_fee,
                                 gas_used=r.gas_used, gas_limit=r.gas_limit))
                hint = int(r.block)
                continue
            b = self._block_for(rpc, ts, hint)
            hint = b["number"]
            rows.append(dict(ts=ts, block=b["number"], block_ts=b["timestamp"], base_fee=b["base_fee"],
                             gas_used=b["gas_used"], gas_limit=b["gas_limit"]))
        pd.DataFrame(rows).to_csv(path, index=False)
        self.block_df = pd.DataFrame(rows)

    @staticmethod
    def _block_for(rpc, ts, hint=None):
        """Block lớn nhất có timestamp ≤ ts, hội tụ nhanh nhờ ước lượng 12s/block."""
        latest = rpc.get_block("latest")
        b = hint if hint else latest["number"] - int((latest["timestamp"] - ts) / 12)
        b = max(1, min(b, latest["number"]))
        for _ in range(60):
            t = rpc.get_block(b)["timestamp"]
            if t > ts:
                b = max(1, b - max(1, -(-(t - ts) // 12)))
                continue
            if b >= latest["number"] or rpc.get_block(b + 1)["timestamp"] > ts:
                return rpc.get_block(b)
            b += max(1, (ts - t) // 12)
        raise RuntimeError(f"không hội tụ block cho ts={ts}")

    def _blocks(self):
        if not hasattr(self, "block_df"):
            self.block_df = pd.read_csv(self.out / "block_map.csv")
        return self.block_df

    # ------------------------------------------------------------------ 4. giá quan sát (DefiLlama + CoinGecko)
    def prices(self):
        rows = []
        keys = {s: f"ethereum:{t['address']}" for s, t in pcfg.TOKENS.items()}
        keys["ETH"] = "coingecko:ethereum"
        ok_chunks = err_chunks = 0
        per = max(1, 480 // len(keys))  # DefiLlama giới hạn 500 điểm/request cho tất cả coin gộp → 4 coin × 120 giờ
        for c0 in range(0, len(self.grid) - 1, per):
            start = self.grid[c0]
            r = self.http.get(f"defillama_{c0}", f"{pcfg.DEFILLAMA_COINS}/chart/{','.join(keys.values())}",
                              params=dict(start=start, span=min(per, len(self.grid) - c0), period="1h"))
            if not r["ok"]:
                err_chunks += 1
                self.man.note(f"DefiLlama chunk {iso(start)}: {r['error']}")
                continue
            ok_chunks += 1
            coins = {k.lower(): v for k, v in (r["json"].get("coins") or {}).items()}
            for sym, key in keys.items():
                for p in (coins.get(key.lower(), {}).get("prices") or []):
                    rows.append(dict(ts=int(p["timestamp"]), token=sym, source="defillama", price=p["price"],
                                     confidence=coins[key.lower()].get("confidence")))
        cg_ok = 0
        if not self.skip_cg:
            base, headers = pcfg.COINGECKO_BASE, {}
            if pcfg.COINGECKO_PRO_KEY:
                base, headers = "https://pro-api.coingecko.com/api/v3", {"x-cg-pro-api-key": pcfg.COINGECKO_PRO_KEY}
            elif pcfg.COINGECKO_DEMO_KEY:
                headers = {"x-cg-demo-api-key": pcfg.COINGECKO_DEMO_KEY}
            ids = {s: t["coingecko_id"] for s, t in pcfg.TOKENS.items()}
            ids["ETH"] = "ethereum"
            for sym, cid in ids.items():
                time.sleep(pcfg.COINGECKO_DELAY_S)
                r = self.http.get(f"coingecko_{sym}", f"{base}/coins/{cid}/market_chart/range",
                                  params={"vs_currency": "usd", "from": self.grid[0], "to": self.grid[-1]}, headers=headers)
                if not r["ok"]:
                    self.man.note(f"CoinGecko {sym}: {r['error']}")
                    continue
                cg_ok += 1
                for ms, price in r["json"].get("prices") or []:
                    rows.append(dict(ts=int(ms / 1000), token=sym, source="coingecko", price=price, confidence=None))
        price_path = self.out / "prices_observed.csv"
        fresh = pd.DataFrame(rows, columns=["ts", "token", "source", "price", "confidence"])
        if price_path.exists():
            cached = pd.read_csv(price_path)
            fresh = pd.concat([cached, fresh], ignore_index=True)
        if not fresh.empty:
            fresh = fresh.drop_duplicates(["ts", "token", "source"], keep="last").sort_values(["ts", "token", "source"])
        fresh.to_csv(price_path, index=False)
        self.man.step("prices", "ok" if rows else "error", defillama_chunks_ok=ok_chunks, defillama_chunks_err=err_chunks,
                      coingecko_series_ok=cg_ok, rows=len(rows))

    # ------------------------------------------------------------------ 5. gas theo giờ
    def gas(self):
        self._need(self.rpc_main and (self.out / "block_map.csv").exists(), "RPC + block_map.csv")
        rpc, bm = self.rpc_main, self._blocks()
        rows, consecutive, stop = [], 0, False
        for r in bm.itertuples():
            prio = None
            if not stop:
                try:
                    fh = rpc.call("eth_feeHistory", [hex(10), hex(int(r.block)), [50]])
                    vals = [int(x[0], 16) for x in fh.get("reward") or [] if x]
                    prio = int(statistics.median(vals)) if vals else None
                    consecutive = 0
                except (RpcError, RpcTransportError):
                    consecutive += 1
                    if consecutive >= 10:
                        stop = True
                        self.man.note("eth_feeHistory không có dữ liệu ở block cũ → priority fee sẽ được ước lượng từ receipt mẫu (derived_stat)")
            rows.append(dict(ts=r.ts, block=r.block, prio_p50_wei=prio))
        gas_path = self.out / "gas_priority_observed.csv"
        fresh = pd.DataFrame(rows)
        if gas_path.exists():
            fresh = pd.concat([pd.read_csv(gas_path), fresh], ignore_index=True)
        if not fresh.empty:
            fresh = fresh.drop_duplicates(["ts"], keep="last").sort_values("ts")
        fresh.to_csv(gas_path, index=False)

    # ------------------------------------------------------------------ 6. state theo giờ (cần archive)
    def state(self):
        if not self.rpc_state:
            self.man.step("state", "skipped", reason="không có endpoint archive state")
            return
        self._need(self.pools and (self.out / "block_map.csv").exists(), "pools + block_map.csv")
        rpc, bm = self.rpc_state, self._blocks()
        for key, pool in self.pools.items():
            path = self.out / f"state_observed_{key}.csv"
            cols = ["ts", "block"] + [f"bal_raw_{i}" for i in range(pool["n"])] + ["A", "fee_1e10", "lp_supply"]
            done = set(pd.read_csv(path)["ts"]) if path.exists() else set()
            new = not path.exists()
            consecutive = 0
            with open(path, "a", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(cols)
                for r in bm.itertuples():
                    if r.ts in done:
                        continue
                    b = int(r.block)
                    try:
                        bal = [uint(pcall(rpc, pool["address"], f"balances({pool['idx_type']})", i, block=b)) for i in range(pool["n"])]
                        w.writerow([r.ts, b, *bal, try_uint(rpc, pool["address"], "A()", block=b),
                                    try_uint(rpc, pool["address"], "fee()", block=b),
                                    try_uint(rpc, pool["lp"], "totalSupply()", block=b)])
                        consecutive = 0
                    except (RpcError, RpcTransportError) as e:
                        consecutive += 1
                        if consecutive >= 5:
                            self.man.note(f"state[{key}] dừng sớm: {str(e)[:150]}")
                            break

    # ------------------------------------------------------------------ 7. events (swap + LP)
    def _chunks(self):
        bm = self._blocks()
        lo0, head = int(bm.block.iloc[0]) + 1, self.head["number"]
        return [(lo, min(lo + BPD - 1, head)) for lo in range(lo0, head + 1, BPD)]

    def _logs_chunk(self, rpc, address, topics, lo, hi, tag):
        cp = self.out / "raw_logs" / tag / f"{lo}_{hi}.json.gz"
        if cp.exists():
            return _read_gz(cp)
        logs, info = rpc.get_logs_adaptive(address, topics, lo, hi, span=2000, max_requests=50_000)
        _write_gz(cp, logs)
        return logs

    def events(self):
        self._need(self.pools and (self.out / "block_map.csv").exists(), "pools + block_map.csv")
        for key, pool in self.pools.items():
            self.man.reset_ranges(f"{key}/logs")
            all_logs = []
            if self.rpc_logs:
                for lo, hi in self._chunks():
                    try:
                        all_logs += self._logs_chunk(self.rpc_logs, pool["address"], None, lo, hi, f"{key}_pool")
                        self.man.add_range(f"{key}/logs", lo, hi, "ok")
                    except (RpcError, RpcTransportError) as e:
                        self.man.add_range(f"{key}/logs", lo, hi, f"error: {str(e)[:120]}")
            self.man.save()
            self._decode_events(key, pool, all_logs)
            self._swaps_from_curve_api(key, pool)   # luôn lấy: nguồn dự phòng khi RPC thiếu log + dùng đối chiếu chéo
            self._crosscheck_api_vs_rpc(key, pool)

    def _decode_events(self, key, pool, logs):
        bm = self._blocks()
        swaps, lps, unknown = [], [], {}
        for lg in logs:
            try:
                d = decode_log(lg, CATALOG)
            except ValueError:
                unknown["decode_error"] = unknown.get("decode_error", 0) + 1
                continue
            if d is None:
                t = (lg["topics"] or ["none"])[0]
                unknown[KNOWN_NON_POOL_TOPICS.get(t, t)] = unknown.get(KNOWN_NON_POOL_TOPICS.get(t, t), 0) + 1
                continue
            base = dict(block=int(lg["blockNumber"], 16), tx=lg["transactionHash"], log_index=int(lg["logIndex"], 16))
            a, dec = d["args"], pool["decimals"]
            if d["event"] == "TokenExchange":
                swaps.append(dict(base, buyer=a["buyer"], sold_id=a["sold_id"], bought_id=a["bought_id"],
                                  sold_amount=a["tokens_sold"] / 10 ** dec[a["sold_id"]],
                                  bought_amount=a["tokens_bought"] / 10 ** dec[a["bought_id"]]))
            else:
                row = dict(base, event=d["event"], provider=a["provider"], token_supply_raw=a.get("token_supply"))
                for i in range(pool["n"]):
                    arr = a.get("token_amounts")
                    row[f"amount_{pool['symbols'][i]}"] = arr[i] / 10 ** dec[i] if arr else None
                    fee_arr = a.get("fees")
                    row[f"fee_{pool['symbols'][i]}"] = fee_arr[i] / 10 ** dec[i] if fee_arr else None
                if d["event"] == "RemoveLiquidityOne":
                    tid = a.get("token_id")
                    row["coin_id"] = tid
                    row["coin_amount"] = a["coin_amount"] / 10 ** dec[tid] if tid is not None else None
                    row["coin_amount_raw"] = a["coin_amount"]
                    row["lp_burned_raw"] = a["token_amount"]
                lps.append(row)
        for name, rows in (("swaps", swaps), ("lp", lps)):
            df = pd.DataFrame(rows)
            if not df.empty:
                df["ts"] = self._event_ts(df["block"].to_numpy(), bm)
                df["ts_method"] = self.ts_mode if self.ts_mode != "exact" else "exact"
                df["source"] = "rpc_logs"
            df.to_csv(self.out / f"events_{name}_{key}.csv", index=False)
        self.man.d["pools"][key]["unknown_topics"] = unknown
        self.man.d["pools"][key]["events"] = dict(swaps=len(swaps), lp=len(lps))
        self.man.save()

    def _event_ts(self, blocks, bm):
        if self.ts_mode == "exact":
            cache = {}
            out = []
            for b in blocks:
                b = int(b)
                if b not in cache:
                    cache[b] = self.rpc_main.get_block(b)["timestamp"]
                out.append(cache[b])
            return np.array(out)
        return np.rint(np.interp(blocks, bm.block.to_numpy(), bm.block_ts.to_numpy())).astype(np.int64)

    def _swaps_from_curve_api(self, key, pool):
        rows, start = [], self.grid[0]
        for page in range(1, 3000):
            r = self.http.get(f"curve_prices_trades_{key}_{page}", f"https://prices.curve.finance/v1/trades/all/ethereum/{pool['address']}",
                              params=dict(per_page=100, page=page))
            if not r["ok"]:
                self.man.note(f"Curve Prices API trades [{key}] trang {page}: {r['error']}")
                break
            data = r["json"].get("data") or []
            if not data:
                break
            rows += data
            ts = [self._parse_time(x.get("time")) for x in data]
            if all(t is not None and t < start for t in ts):
                break
        raw = pd.DataFrame(rows)
        if not raw.empty:
            raw["ts"] = [self._parse_time(x) for x in raw.get("time", [])]
        raw.to_csv(self.out / f"events_swaps_curveapi_{key}.csv", index=False)   # bản gốc để truy xuất
        norm, problems = normalise_curve_trades(raw, pool)
        norm.to_csv(self.out / f"events_swaps_api_{key}.csv", index=False)
        self.man.reset_ranges(f"{key}/swaps_api")
        info = dict(raw_rows=len(raw), normalised_rows=len(norm), problems=problems)
        if not norm.empty:
            self.man.add_range(f"{key}/swaps_api", int(norm.block.min()), int(norm.block.max()), "ok")
            info.update(first=iso(int(norm.ts.min())), last=iso(int(norm.ts.max())), max_block=int(norm.block.max()))
        self.man.d["pools"][key]["curve_api_swaps"] = info
        for pr in problems:
            self.man.note(f"[{key}] Curve API swaps: {pr}")
        self.man.save()

    def _crosscheck_api_vs_rpc(self, key, pool):
        """So (tx, log_index) của swap API với eth_getLogs RPC trên ~8 giờ gần nhất (RPC công khai đọc được log gần)."""
        info = self.man.d["pools"][key].get("curve_api_swaps") or {}
        rpc = self.rpc_logs or self.rpc_main
        if not rpc or not info.get("max_block"):
            return
        try:
            hi = min(self.head["number"], info["max_block"])
            lo = hi - S.API_CROSSCHECK_BLOCKS
            swap_topic = next(t for t, sp in CATALOG.items() if sp["name"] == "TokenExchange")
            logs, _ = rpc.get_logs_adaptive(pool["address"], [swap_topic], lo, hi, max_requests=5000)
            rk = {(lg["transactionHash"].lower(), int(lg["logIndex"], 16)) for lg in logs}
            api = pd.read_csv(self.out / f"events_swaps_api_{key}.csv")
            api = api[(api.block >= lo) & (api.block <= hi)]
            ak = set(zip(api.tx, api.log_index))
            res = dict(blocks=[lo, hi], endpoint=rpc.host, **crosscheck_sets(rk, ak))
            self.man.d["pools"][key]["crosscheck_api_vs_rpc"] = res
            if res["rpc_n"] and (res["match_ratio"] < 0.99 or res["api_only"]):
                self.man.note(f"[{key}] đối chiếu API↔RPC lệch: {res} → độ đầy đủ của API chưa được xác nhận")
        except (RpcError, RpcTransportError) as e:
            self.man.note(f"[{key}] không đối chiếu được API↔RPC: {str(e)[:150]}")
        self.man.save()

    def liquidity_api(self):
        """Thăm dò endpoint liquidity/LP của Curve Prices API qua openapi.json; schema chưa xác minh → chỉ lưu bản gốc."""
        self._need(self.pools, "pools")
        r = self.http.get("curve_prices_openapi", "https://prices.curve.finance/feeds-docs/openapi.json")
        if not r["ok"]:
            self.man.step("liquidity_api", "skipped", reason=f"openapi.json: {r['error']}")
            return
        paths = list((r["json"].get("paths") or {}))
        cand = [p for p in paths if re.search(r"liquidity", p, re.I)]
        self.man.d["curve_api_liquidity_paths"] = cand
        got = 0
        for key, pool in self.pools.items():
            for path in cand:
                if re.search(r"\{(?!chain|pool|address)[^}]+\}", path):
                    continue
                url = "https://prices.curve.finance" + re.sub(r"\{[^}]*chain[^}]*\}", "ethereum",
                                                              re.sub(r"\{[^}]*(pool|address)[^}]*\}", pool["address"], path))
                rr = self.http.get(f"curve_prices_liquidity_{key}", url, params=dict(per_page=100, page=1))
                if rr["ok"]:
                    data = rr["json"].get("data") if isinstance(rr["json"], dict) else rr["json"]
                    if data:
                        pd.DataFrame(data).to_csv(self.out / f"events_lp_curveapi_{key}_UNVERIFIED.csv", index=False)
                        got += 1
                        break
        self.man.step("liquidity_api", "ok" if got else "skipped", paths=cand,
                      reason="" if got else "không tìm thấy endpoint liquidity dùng được → LP events chỉ có từ log RPC")

    @staticmethod
    def _parse_time(x):
        try:
            return int(dt.datetime.strptime(str(x)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
        except ValueError:
            return None

    # ------------------------------------------------------------------ 8. ERC20 Transfer của pool (để dựng lại reserves)
    def transfers(self):
        self._need(self.pools and (self.out / "block_map.csv").exists(), "pools + block_map.csv")
        need = self.transfers_policy == "always" or (self.transfers_policy == "auto" and not self.rpc_state)
        if not need or not self.rpc_logs:
            self.man.step("transfers", "skipped", reason="không cần (đã có state archive)" if not need else "không có endpoint đọc logs 30 ngày")
            return
        for key, pool in self.pools.items():
            rows = []
            for tok, sym in zip(pool["coins"], pool["symbols"]):
                rk = f"{key}/transfers/{sym}"
                self.man.reset_ranges(rk)
                for lo, hi in self._chunks():
                    try:
                        legs = {"out": [TRANSFER_T0, _pad(pool["address"])], "in": [TRANSFER_T0, None, _pad(pool["address"])]}
                        part = []
                        for d, topics in legs.items():
                            for lg in self._logs_chunk(self.rpc_logs, tok, topics, lo, hi, f"{key}_{sym}_{d}"):
                                part.append(dict(block=int(lg["blockNumber"], 16), log_index=int(lg["logIndex"], 16),
                                                 tx=lg["transactionHash"], token=sym, direction=d, amount_raw=int(lg["data"], 16)))
                        rows += part
                        self.man.add_range(rk, lo, hi, "ok")
                    except (RpcError, RpcTransportError) as e:
                        self.man.add_range(rk, lo, hi, f"error: {str(e)[:120]}")
            df = pd.DataFrame(rows, columns=["block", "log_index", "tx", "token", "direction", "amount_raw"])
            df = df.drop_duplicates(["tx", "log_index", "token", "direction"])
            df["amount_raw"] = df["amount_raw"].astype(object)
            df.to_csv(self.out / f"transfers_{key}.csv", index=False)
            self.man.save()

    # ------------------------------------------------------------------ 9. mẫu gasUsed của swap thật
    def swap_gas_sample(self):
        self._need(self.rpc_main and self.pools, "RPC + pools")
        rows, dead, t0 = [], set(), time.time()
        order = [self.rpc_main] + [r for r in getattr(self, "rpc_ok", self.rpcs) if r is not self.rpc_main]
        stopped = False
        for key in self.pools:
            df = pd.DataFrame()
            for name in (f"events_swaps_{key}.csv", f"events_swaps_api_{key}.csv"):   # ưu tiên RPC, dự phòng API
                p = self.out / name
                if p.exists() and p.stat().st_size > 10:
                    try:
                        df = pd.read_csv(p)
                    except pd.errors.EmptyDataError:
                        continue
                    if not df.empty:
                        break
            if df.empty:
                continue
            df = df.sort_values("block").drop_duplicates("tx")
            idx = np.linspace(0, len(df) - 1, min(S.GAS_SAMPLES, len(df))).astype(int)
            txs = list(zip(df["tx"].iloc[idx], df["block"].iloc[idx]))
            for n, (h, blk) in enumerate(txs, 1):
                if time.time() - t0 > S.GAS_SAMPLE_MAX_SECONDS:
                    stopped = True
                    break
                last = "receipt rỗng"
                for rpc in order:
                    if rpc in dead:
                        continue
                    try:
                        rc = rpc.call("eth_getTransactionReceipt", [h])
                        if not rc:
                            continue
                        b = rpc.get_block(int(rc["blockNumber"], 16))
                        egp = int(rc["effectiveGasPrice"], 16)
                        rows.append(dict(pool=key, tx=h, block=int(rc["blockNumber"], 16), block_ts=b["timestamp"],
                                         gas_used=int(rc["gasUsed"], 16), effective_gas_price=egp, base_fee_wei=b["base_fee"],
                                         priority_wei=egp - (b["base_fee"] or 0), status=int(rc["status"], 16)))
                        break
                    except RpcTransportError as e:   # endpoint hỏng/quá tải: loại khỏi phần còn lại để khỏi chờ lặp lại
                        dead.add(rpc)
                        last = str(e)[:100]
                        self.man.note(f"swap_gas_sample: loại {rpc.host} ({last})")
                    except RpcError as e:
                        last = str(e)[:100]
                else:
                    self.man.note(f"receipt {h[:10]}… không đọc được: {last}")
                if n % 10 == 0:
                    print(f"[collect]   receipt {key}: {n}/{len(txs)} (mẫu hợp lệ {len(rows)}, {time.time() - t0:.0f}s)", flush=True)
            if stopped:
                break
        if stopped:
            self.man.note(f"swap_gas_sample dừng sớm do hết ngân sách {S.GAS_SAMPLE_MAX_SECONDS}s; có {len(rows)} mẫu")
        pd.DataFrame(rows, columns=["pool", "tx", "block", "block_ts", "gas_used", "effective_gas_price", "base_fee_wei",
                                    "priority_wei", "status"]).to_csv(self.out / "swap_gas_sample.csv", index=False)
