"""Các kiểm thử nguồn dữ liệu. Nguyên tắc: kiểm tra NỘI DUNG (token, pool, đơn vị, timestamp, đối chiếu chéo),
không chỉ HTTP 200. Không tạo/điền dữ liệu; thiếu thì ghi 'lack' kèm nguyên nhân."""
from __future__ import annotations

import re
import statistics
import time
import traceback
from collections import Counter

from . import config as cfg
from .core import (KNOWN_NON_POOL_TOPICS, RpcError, RpcTransportError, build_event_catalog, calldata, concentration,
                   decode_log, decode_params, decode_string, iso, LP_EVENTS, SWAP_EVENTS, topic0)

G_PEG, G_POOL, G_RES = "Giá & peg", "Thông tin pool", "Reserves/thanh khoản"
G_SWAP, G_LP, G_GAS, G_RPC = "Lịch sử swap", "LP events", "Gas/phí giao dịch", "Hạ tầng RPC"
BPD = cfg.BLOCKS_PER_DAY
CATALOG = build_event_catalog()
LP_TOPICS = [t for t, s in CATALOG.items() if s["name"] in LP_EVENTS]


class Dependency(Exception):
    """Check không chạy được vì bước phụ thuộc (RPC/pool) chưa đạt."""


class Ctx:
    def __init__(self, store, http, rpcs, days=1):
        self.store, self.http, self.rpcs, self.days = store, http, rpcs, days
        self.results, self.pools, self.state = [], {}, {}
        self.rpc = self.archive = self.logs_rpc = None
        self.eth_usd = None
        self.latest = None
        # cửa sổ mặc định theo đồng hồ hệ thống để các nguồn HTTP độc lập với RPC; set_window() sẽ ghi đè bằng block thật
        self.end_ts = int(time.time())
        self.start_ts = self.end_ts - days * 86400
        self.start_block = self.end_block = None

    # cửa sổ thời gian cố định cho toàn bộ lần chạy
    def set_window(self):
        self.latest = self.rpc.get_block("latest")
        self.end_block = self.latest["number"]
        self.end_ts = self.latest["timestamp"]
        self.start_block = self.end_block - self.days * BPD
        self.start_ts = self.rpc.get_block(self.start_block)["timestamp"]  # ts thật của block đầu cửa sổ

    def need(self, rpc, what):
        if rpc is None:
            raise Dependency(f"không có RPC endpoint khả dụng cho: {what}")
        return rpc


class Check:
    def __init__(self, ctx, group, source, name):
        self.ctx, self.group, self.source, self.name = ctx, group, source, name
        self.ok, self.missing, self.causes, self.provides, self.raw = [], [], [], [], []
        self.details, self.forced = {}, None

    def got(self, *f): self.ok.extend(f)

    def lack(self, f, cause):
        self.missing.append(f)
        self.causes.append(f"{f}: {cause}")

    def expect(self, cond, f, cause):
        (self.got(f) if cond else self.lack(f, cause))
        return bool(cond)

    def provide(self, tag): self.provides.append(tag)

    def fetch(self, name, url, **kw):
        r = self.ctx.http.get(name, url, **kw)
        if r["raw"]:
            self.raw.append(r["raw"])
        if r["error_kind"] == "network":
            self.forced = "UNREACHABLE"
        return r

    def http_fail(self, r, field):
        hint = ""
        if r["status"] in (401, 403):
            hint = " (bị chặn/cần API key)"
        elif r["status"] == 429:
            hint = " (rate limit)"
        self.lack(field, f"{r['error']}{hint}")

    def __enter__(self): return self

    def __exit__(self, et, ev, tb):
        if ev is not None:
            if not isinstance(ev, Exception):
                return False
            if isinstance(ev, Dependency):
                self.forced = "SKIPPED"
                self.causes.append(f"phụ thuộc: {ev}")
                ev = None
            elif isinstance(ev, RpcTransportError) and str(ev).startswith("network"):
                self.forced = "UNREACHABLE"
        if ev is not None:
            self.lack("kết nối" if self.forced == "UNREACHABLE" else "exception", f"{type(ev).__name__}: {str(ev)[:300]}")
            self.details["traceback_tail"] = traceback.format_exc()[-800:]
        status = self.forced or ("PASS" if self.ok and not self.missing else "PARTIAL" if self.ok else "FAIL")
        self.ctx.results.append(dict(group=self.group, source=self.source, check=self.name, status=status,
                                     fields_ok=self.ok, fields_missing=self.missing, causes=self.causes,
                                     provides=self.provides, raw=self.raw, details=self.details))
        return True


# ----------------------------------------------------------------------------- helpers
def pcall(rpc, to, sig, *args, block="latest"):
    return rpc.eth_call(to, calldata(sig, *args), block)


def uint(h, i=0):
    return int(h[2 + 64 * i: 2 + 64 * (i + 1)], 16)


def try_uint(rpc, to, sig, *args, block="latest"):
    try:
        r = pcall(rpc, to, sig, *args, block=block)
        return uint(r) if r and r != "0x" else None
    except RpcError:
        return None


def balances_at(rpc, pool, block):
    sig = f"balances({pool['idx_type']})"
    return [uint(pcall(rpc, pool["address"], sig, i, block=block)) for i in range(pool["n"])]


# ----------------------------------------------------------------------------- RPC infra
def check_rpc_endpoints(ctx):
    pool_addr = cfg.POOLS["3pool"]["address"]
    caps = []
    for rpc in ctx.rpcs:
        with Check(ctx, G_RPC, f"RPC {rpc.host}", "chainId / độ mới / getLogs range / archive state") as c:
            cap = {"host": rpc.host, "chain_ok": False, "fresh": False, "max_logs_span": 0, "archive_days": []}
            caps.append(cap)
            c.details["capability"] = cap
            cid = int(rpc.call("eth_chainId"), 16)
            cap["chain_ok"] = c.expect(cid == 1, "chainId=1", f"chainId={cid}")
            lb = rpc.get_block("latest")
            age = time.time() - lb["timestamp"]
            cap["fresh"] = c.expect(age < 180, "latest_block_fresh", f"block mới nhất cũ {age:.0f}s")
            for span in (100, 1000, 10000):
                try:
                    rpc.get_logs(pool_addr, None, lb["number"] - span, lb["number"] - 1)
                    cap["max_logs_span"] = span
                except RpcError as e:
                    cap[f"logs_error_{span}"] = e.message[:150]
                    break
            c.expect(cap["max_logs_span"] >= 1000, f"getLogs_span>={1000}",
                     cap.get("logs_error_1000") or cap.get("logs_error_100") or "không rõ")
            for d in cfg.ARCHIVE_DEPTH_DAYS:
                try:
                    r = pcall(rpc, pool_addr, "balances(uint256)", 0, block=lb["number"] - d * BPD)
                    good = int(r, 16) > 0
                    err = "trả về 0/rỗng"
                except RpcError as e:
                    good, err = False, e.message[:150]
                if good:
                    cap["archive_days"].append(d)
                c.expect(good, f"archive_state_{d}d", err)
            cap["logs_depth_days"] = []
            span = max(10, min(cap["max_logs_span"] or 10, 100))
            for d in cfg.ARCHIVE_DEPTH_DAYS:
                lo = lb["number"] - d * BPD
                try:
                    rpc.get_logs(pool_addr, None, lo, lo + span - 1)
                    cap["logs_depth_days"].append(d)
                    good, err = True, ""
                except RpcError as e:
                    good, err = False, e.message[:150]
                c.expect(good, f"getLogs_depth_{d}d", err)
    usable = [(r, k) for r, k in zip(ctx.rpcs, caps) if k.get("chain_ok") and k.get("fresh")]
    if usable:
        ctx.rpc = usable[0][0]
        ctx.archive = max(usable, key=lambda x: (len(x[1]["archive_days"]), max(x[1]["archive_days"], default=0)))[0]
        if not caps[ctx.rpcs.index(ctx.archive)]["archive_days"]:
            ctx.archive = None
        ctx.logs_rpc = max(usable, key=lambda x: x[1]["max_logs_span"])[0]
        ctx.set_window()


# ----------------------------------------------------------------------------- pool discovery & on-chain info
def check_curve_api_pools(ctx):
    ctx.pools.setdefault("3pool", dict(cfg.POOLS["3pool"]))  # 3pool luôn được kiểm tra on-chain dù API lỗi
    with Check(ctx, G_POOL, "Curve API getPools (ethereum)", "khám phá pool / TVL") as c:
        data = None
        for i, url in enumerate(cfg.CURVE_POOLS_API_CANDIDATES):
            r = c.fetch(f"curve_getPools_{i}", url)
            if r["ok"]:
                try:
                    data = r["json"]["data"]["poolData"]
                    c.details["endpoint_used"] = url
                    break
                except (KeyError, TypeError):
                    c.lack("schema", f"{url}: thiếu data.poolData")
            else:
                c.http_fail(r, f"endpoint[{i}]")
        if data is None:
            if cfg.USDC_USDT_OVERRIDE:
                ctx.pools["usdc_usdt"] = dict(address=cfg.USDC_USDT_OVERRIDE, lp=None, expect=["USDC", "USDT"],
                                              source="env CURVE_USDC_USDT_POOL")
            return
        c.got("poolData")
        tok = {k: v["address"] for k, v in cfg.TOKENS.items()}
        pair = {tok["USDC"], tok["USDT"]}
        by_addr = {p.get("address", "").lower(): p for p in data}
        p3 = by_addr.get(cfg.POOLS["3pool"]["address"])
        if p3:
            c.got("3pool_listed")
            c.details["3pool_api"] = {k: p3.get(k) for k in ("name", "usdTotal", "lpTokenAddress",
                                                            "amplificationCoefficient", "implementation")}
            if p3.get("lpTokenAddress"):
                ctx.pools["3pool"] = dict(cfg.POOLS["3pool"], lp=p3["lpTokenAddress"].lower())
        else:
            c.lack("3pool_listed", "API không liệt kê địa chỉ 3pool")
        cands = []
        for p in data:
            addrs = {(x.get("address") or "").lower() for x in p.get("coins", [])}
            if addrs == pair:
                cands.append(p)
        cands.sort(key=lambda p: -(p.get("usdTotal") or 0))
        c.details["usdc_usdt_candidates"] = [{k: p.get(k) for k in ("address", "name", "usdTotal", "lpTokenAddress")}
                                             for p in cands[:5]]
        if cfg.USDC_USDT_OVERRIDE:
            ctx.pools["usdc_usdt"] = dict(address=cfg.USDC_USDT_OVERRIDE, lp=None, expect=["USDC", "USDT"],
                                          source="env CURVE_USDC_USDT_POOL")
            c.got("usdc_usdt_pool(env override)")
        elif cands:
            p = cands[0]
            ctx.pools["usdc_usdt"] = dict(address=p["address"].lower(), lp=(p.get("lpTokenAddress") or "").lower() or None,
                                          expect=["USDC", "USDT"], source="Curve API (TVL cao nhất, cần xác nhận)")
            c.got("usdc_usdt_pool_candidate")
            if len(cands) > 1:
                c.details["note"] = f"Có {len(cands)} pool chỉ gồm USDC+USDT; tạm chọn TVL cao nhất, cần bạn xác nhận."
        else:
            c.lack("usdc_usdt_pool", "Curve API không liệt kê pool Ethereum nào chỉ gồm USDC+USDT. "
                                     "KHÔNG thay thế bằng pool khác; cần bạn chỉ định địa chỉ (CURVE_USDC_USDT_POOL).")


def check_pool_onchain(ctx, key):
    pool = ctx.pools.get(key)
    with Check(ctx, G_POOL, f"Ethereum RPC eth_call [{key}]", "metadata on-chain") as c:
        if not pool:
            raise Dependency("chưa xác định được pool")
        rpc = ctx.need(ctx.rpc, "pool metadata")
        addr = pool["address"]
        c.expect(len(rpc.call("eth_getCode", [addr, "latest"])) > 4, "contract_code", "địa chỉ không có bytecode")
        idx_type = None
        for t in ("uint256", "int128"):
            if try_uint_addr(rpc, addr, f"coins({t})", 0) is not None:
                idx_type = t
                break
        if not idx_type:
            c.lack("coins(i)", "không gọi được coins(uint256|int128) – có thể không phải pool Curve StableSwap")
            return
        pool["idx_type"] = idx_type
        coins = []
        for i in range(8):
            a = try_uint_addr(rpc, addr, f"coins({idx_type})", i)
            if not a:
                break
            coins.append(a)
        pool["n"], pool["coins"] = len(coins), coins
        sym_by_addr = {v["address"]: k for k, v in cfg.TOKENS.items()}
        syms, decs = [], []
        for a in coins:
            decs.append(try_uint(rpc, a, "decimals()"))
            try:
                syms.append(decode_string(pcall(rpc, a, "symbol()")))
            except (RpcError, ValueError):
                syms.append(None)
        pool["symbols"], pool["decimals"] = syms, decs
        c.details.update(coins=coins, symbols=syms, decimals=decs)
        known = [sym_by_addr.get(a) for a in coins]
        c.expect(sorted(x for x in known if x) == sorted(pool["expect"]) and None not in known, "coins_match_expected",
                 f"coins={known}, kỳ vọng={pool['expect']}")
        c.expect(all(decs[i] == cfg.TOKENS[k]["decimals"] for i, k in enumerate(known) if k), "decimals_match",
                 f"decimals={decs}")
        c.got("coins", "symbols", "decimals") if None not in syms and None not in decs else c.lack("symbols/decimals", "đọc lỗi")
        for fname, sig in (("A", "A()"), ("fee", "fee()"), ("admin_fee", "admin_fee()"), ("virtual_price", "get_virtual_price()")):
            v = try_uint(rpc, addr, sig)
            c.details[fname] = v
            c.expect(v is not None and v > 0, fname, f"{sig} không trả về giá trị >0")
        lp = pool.get("lp")
        if not lp:
            for sig in ("lp_token()", "token()"):
                a = try_uint_addr(rpc, addr, sig)
                if a:
                    lp = a
                    break
        lp = lp or addr  # NG pool: LP token chính là pool
        ts = try_uint(rpc, lp, "totalSupply()")
        try:
            lsym = decode_string(pcall(rpc, lp, "symbol()"))
        except (RpcError, ValueError):
            lsym = None
        pool["lp"] = lp
        c.details.update(lp_token=lp, lp_symbol=lsym, lp_total_supply=ts)
        c.expect(ts is not None and ts > 0 and lsym, "lp_token(symbol,totalSupply)", "không xác minh được LP token")
        if not c.missing:
            pool["verified"] = True
            c.provide(f"pool_info:{key}")


def try_uint_addr(rpc, to, sig, *args):
    try:
        r = pcall(rpc, to, sig, *args)
    except RpcError:
        return None
    if not r or r == "0x" or len(r) < 66:
        return None
    v = int(r, 16)
    return ("0x" + r[-40:]) if v else None


# ----------------------------------------------------------------------------- reserves
def check_reserves(ctx, key):
    pool = ctx.pools.get(key)
    with Check(ctx, G_RES, f"Ethereum RPC eth_call [{key}]", "balances / virtual_price / lịch sử theo block") as c:
        if not pool or not pool.get("verified"):
            raise Dependency("pool chưa được xác minh ở bước metadata")
        rpc, arc = ctx.need(ctx.rpc, "reserves"), ctx.archive
        n, addr = pool["n"], pool["address"]
        bal = balances_at(rpc, pool, ctx.end_block)
        erc = [uint(pcall(rpc, a, "balanceOf(address)", addr, block=ctx.end_block)) for a in pool["coins"]]
        c.details["balances_now"] = dict(block=ctx.end_block, balances=bal, erc20_balanceOf=erc)
        c.expect(all(b > 0 for b in bal), "balances(i) hiện tại", f"balances={bal}")
        c.expect(all(e >= b for e, b in zip(erc, bal)), "đối chiếu ERC20.balanceOf >= balances",
                 f"balanceOf={erc} < balances={bal}")
        c.expect(try_uint(rpc, addr, "get_virtual_price()") not in (None, 0), "virtual_price hiện tại", "lỗi")
        # ánh xạ giờ -> block
        hours = [(ctx.end_ts // 3600) * 3600 - 3600 * k for k in (1, 6, 12) if 3600 * k <= ctx.days * 86400]
        mapped = []
        for h in hours:
            b = rpc.block_at_or_before(h)
            nxt = rpc.get_block(b["number"] + 1)
            good = b["timestamp"] <= h < nxt["timestamp"]
            mapped.append(dict(target=iso(h), block=b["number"], block_ts=iso(b["timestamp"]), exact_bracket=good))
        c.details["hourly_block_mapping"] = mapped
        c.expect(mapped and all(m["exact_bracket"] for m in mapped), "ánh xạ timestamp→block (theo giờ)",
                 "không tìm được block bao quanh timestamp")
        # state lịch sử (cần archive)
        if arc is None:
            c.lack("reserves lịch sử", "không endpoint nào trả state cũ (cần archive node: Alchemy/Infura/QuickNode/Ankr key)")
            return
        hist = []
        for m in mapped:
            try:
                hist.append(dict(block=m["block"], balances=balances_at(arc, pool, m["block"])))
            except RpcError as e:
                hist.append(dict(block=m["block"], error=e.message[:150]))
        c.details["hourly_hist"] = hist
        c.expect(hist and all("balances" in h and all(x > 0 for x in h["balances"]) for h in hist),
                 "balances tại block theo giờ (trong cửa sổ)", f"{[h.get('error') for h in hist]}")
        for d in (30, 90):
            blk = ctx.end_block - d * BPD
            try:
                b = arc.get_block(blk)
                bl = balances_at(arc, pool, blk)
                vp = try_uint(arc, addr, "get_virtual_price()", block=blk)
                c.details[f"depth_{d}d"] = dict(block=blk, ts=iso(b["timestamp"]), balances=bl, virtual_price=vp)
                c.expect(all(x > 0 for x in bl) and vp, f"state sâu {d} ngày (balances+virtual_price)", "giá trị rỗng/0")
            except RpcError as e:
                c.lack(f"state sâu {d} ngày", e.message[:150])
        if not c.missing:
            c.provide(f"reserves:{key}")


# ----------------------------------------------------------------------------- events (swap + LP)
def window_logs(ctx, key):
    st = ctx.state.setdefault(key, {})
    if "logs" not in st:
        pool, rpc = ctx.pools[key], ctx.need(ctx.logs_rpc, "getLogs")
        logs, info = rpc.get_logs_adaptive(pool["address"], None, ctx.start_block, ctx.end_block)
        st["logs"], st["info"] = logs, info
        st["raw"] = ctx.store.save(f"{key}_logs_window", dict(endpoint=rpc.host, from_block=ctx.start_block,
                                                            to_block=ctx.end_block, info=info, logs=logs))
    return st["logs"], st["info"], st["raw"]


def decode_all(logs, pool_addr):
    dec, unknown, bad = [], Counter(), 0
    for lg in logs:
        try:
            d = decode_log(lg, CATALOG)
        except ValueError:
            bad += 1
            continue
        if d is None:
            t0 = (lg["topics"] or ["no_topic"])[0]
            unknown[KNOWN_NON_POOL_TOPICS.get(t0, t0)] += 1
            continue
        d.update(block=int(lg["blockNumber"], 16), tx=lg["transactionHash"], log_index=int(lg["logIndex"], 16),
                 address=lg["address"].lower(), removed=bool(lg.get("removed")))
        dec.append(d)
    return dec, unknown, bad


def attach_timestamps(rpc, events, c, ctx):
    blocks = sorted({e["block"] for e in events})
    sampled = len(blocks) > cfg.MAX_BLOCKS_FOR_TIMESTAMP
    if sampled:
        step = len(blocks) / cfg.MAX_BLOCKS_FOR_TIMESTAMP
        blocks = [blocks[int(i * step)] for i in range(cfg.MAX_BLOCKS_FOR_TIMESTAMP)]
    ts = {b: rpc.get_block(b)["timestamp"] for b in blocks}
    for e in events:
        e["timestamp"] = ts.get(e["block"])
    have = [e for e in events if e["timestamp"] is not None]
    mono = all(a["timestamp"] <= b["timestamp"] for a, b in zip(have, have[1:]))
    in_win = all(ctx.start_ts <= e["timestamp"] <= ctx.end_ts for e in have)
    c.details["timestamp_coverage"] = dict(events=len(events), with_timestamp=len(have), sampled_blocks=sampled)
    return have, mono, in_win


def check_swaps(ctx, key):
    pool = ctx.pools.get(key)
    with Check(ctx, G_SWAP, f"Ethereum RPC eth_getLogs [{key}]", "TokenExchange") as c:
        if not pool or not pool.get("verified"):
            raise Dependency("pool chưa được xác minh")
        rpc = ctx.need(ctx.logs_rpc, "swap logs")
        logs, info, raw = window_logs(ctx, key)
        c.raw.append(raw)
        dec, unknown, bad = decode_all(logs, pool["address"])
        swaps = [d for d in dec if d["event"] in SWAP_EVENTS]
        n = pool["n"]
        c.details.update(window=dict(from_block=ctx.start_block, to_block=ctx.end_block, from_ts=iso(ctx.start_ts), to_ts=iso(ctx.end_ts)),
                         total_logs=len(logs), swaps=len(swaps), unknown_topics=dict(unknown), decode_errors=bad, getlogs=info)
        if not c.expect(len(swaps) > 0, "swap events trong cửa sổ", "0 swap trong cửa sổ test (mở rộng --days)"):
            return
        valid = [s for s in swaps if s["address"] == pool["address"] and not s["removed"] and
                 s["args"]["sold_id"] != s["args"]["bought_id"] and
                 0 <= s["args"]["sold_id"] < n and 0 <= s["args"]["bought_id"] < n and
                 s["args"]["tokens_sold"] > 0 and s["args"]["tokens_bought"] > 0]
        c.expect(len(valid) == len(swaps), "hợp lệ (đúng pool, id coin, amount>0)", f"{len(swaps) - len(valid)}/{len(swaps)} không hợp lệ")
        c.got("tx_hash", "log_index", "block_number", "buyer", "sold_id", "tokens_sold", "bought_id", "tokens_bought")
        # sanity: tỷ giá thực hiện sau chuẩn hoá decimals
        rates = []
        for s in valid:
            a = s["args"]
            rates.append((a["tokens_bought"] / 10 ** pool["decimals"][a["bought_id"]]) / (a["tokens_sold"] / 10 ** pool["decimals"][a["sold_id"]]))
        out = [r for r in rates if not 0.9 < r < 1.1]
        c.details["exec_rate_stats"] = dict(min=min(rates), median=statistics.median(rates), max=max(rates), outliers_outside_0_9_1_1=len(out))
        c.expect(len(out) / len(rates) < 0.05, "tỷ giá thực hiện hợp lý (0.9–1.1)", f"{len(out)} ngoại lệ")
        have, mono, in_win = attach_timestamps(rpc, swaps, c, ctx)
        c.expect(bool(have) and mono and in_win, "timestamp hợp lệ (tăng dần, trong cửa sổ)", "timestamp thiếu/đảo/ngoài cửa sổ")
        if c.details["timestamp_coverage"]["sampled_blocks"]:
            c.details["timestamp_note"] = f"chỉ tra timestamp mẫu {cfg.MAX_BLOCKS_FOR_TIMESTAMP} block; giai đoạn thu thập sẽ tra đủ"
        ctx.state[key]["swap_events"] = swaps  # lưu sớm để check gas/đối chiếu dùng được dù bước archive lỗi
        c.details["buyer_concentration"] = concentration([s["args"]["buyer"] for s in swaps])
        # đối chiếu chéo với state: balance[sold] tăng đúng tokens_sold (Curve classic) tại block chỉ có 1 event
        per_block = Counter(int(lg["blockNumber"], 16) for lg in logs)
        singles = [s for s in swaps if per_block[s["block"]] == 1]
        sample = [singles[int(i * len(singles) / 5)] for i in range(min(5, len(singles)))]
        if ctx.archive is None:
            c.lack("đối chiếu swap↔Δbalances", "cần archive state")
        elif not sample:
            c.details["reconcile"] = "không có block chỉ chứa 1 event để đối chiếu"
        else:
            rec = []
            for s in sample:
                a = s["args"]
                try:
                    b1, b0 = balances_at(ctx.archive, pool, s["block"]), balances_at(ctx.archive, pool, s["block"] - 1)
                    rec.append(dict(tx=s["tx"], sold_ok=b1[a["sold_id"]] - b0[a["sold_id"]] == a["tokens_sold"],
                                    bought_ok=b0[a["bought_id"]] - b1[a["bought_id"]] >= a["tokens_bought"]))
                except RpcError as e:
                    rec.append(dict(tx=s["tx"], error=e.message[:120]))
            c.details["reconcile"] = rec
            c.expect(all(r.get("sold_ok") and r.get("bought_ok") for r in rec), "đối chiếu swap↔Δbalances",
                     f"không khớp: {[r for r in rec if not (r.get('sold_ok') and r.get('bought_ok'))][:2]}")
        # độ sâu log lịch sử (90 ngày trước)
        lo = ctx.end_block - 90 * BPD
        swap_topic = next(t for t, s in CATALOG.items() if s["name"] == "TokenExchange")
        try:
            old, _ = rpc.get_logs_adaptive(pool["address"], [swap_topic], lo, lo + 1000)
            if not old:
                old, _ = rpc.get_logs_adaptive(pool["address"], None, lo, lo + BPD)
            c.details["depth_90d_logs"] = dict(from_block=lo, logs_found=len(old))
            c.expect(len(old) > 0, "logs lịch sử 90 ngày truy cập được", "không có log ở mốc 90 ngày trước")
        except RpcError as e:
            c.lack("logs lịch sử 90 ngày truy cập được", f"{rpc.host}: {e.message[:150]}")
        if not c.missing:
            c.provide(f"swaps:{key}")


def check_lp_events(ctx, key):
    pool = ctx.pools.get(key)
    with Check(ctx, G_LP, f"Ethereum RPC eth_getLogs [{key}]", "Add/Remove liquidity") as c:
        if not pool or not pool.get("verified"):
            raise Dependency("pool chưa được xác minh")
        rpc = ctx.need(ctx.logs_rpc, "LP logs")
        logs, _, raw = window_logs(ctx, key)
        c.raw.append(raw)
        dec, _, bad = decode_all(logs, pool["address"])
        lp = [d for d in dec if d["event"] in LP_EVENTS]
        used_days = ctx.days
        for d in cfg.LP_FALLBACK_DAYS:
            if lp:
                break
            used_days = d
            raw_logs, info = rpc.get_logs_adaptive(pool["address"], [LP_TOPICS], ctx.end_block - d * BPD, ctx.end_block)
            c.raw.append(ctx.store.save(f"{key}_lp_logs_{d}d", dict(endpoint=rpc.host, info=info, logs=raw_logs)))
            dec2, _, bad = decode_all(raw_logs, pool["address"])
            lp = [x for x in dec2 if x["event"] in LP_EVENTS]
        c.details.update(window_days_used=used_days, lp_events=len(lp), by_type=dict(Counter(e["event"] for e in lp)), decode_errors=bad)
        if used_days != ctx.days:
            c.details["note"] = f"cửa sổ {ctx.days}d không có LP event → mở rộng {used_days}d (ghi rõ để không nhầm tần suất)"
        if not c.expect(len(lp) > 0, "LP events", f"0 LP event trong {cfg.LP_FALLBACK_DAYS[-1]} ngày (không thể xác minh cấu trúc)"):
            return
        n = pool["n"]
        bad_ev, anomalies = [], []
        for e in lp:
            a, reasons = e["args"], []
            if e["address"] != pool["address"]:
                reasons.append("sai địa chỉ phát event")
            if e["removed"]:
                reasons.append("removed=true (reorg)")
            if not re.fullmatch(r"0x[0-9a-f]{40}", a["provider"]):
                reasons.append("provider không hợp lệ")
            amt = a.get("token_amounts")
            if amt is not None and len(amt) != n:
                reasons.append(f"len(token_amounts)={len(amt)} ≠ n_coins={n}")
            if reasons:
                bad_ev.append(dict(tx=e["tx"], event=e["event"], reasons=reasons, args=a))
            elif e["event"] == "RemoveLiquidityOne" and a.get("coin_amount", 1) == 0:
                anomalies.append(dict(tx=e["tx"], note="RemoveLiquidityOne coin_amount=0 (dust)"))
        c.details["invalid_event_samples"] = bad_ev[:5]
        c.details["amount_anomalies"] = dict(count=len(anomalies), samples=anomalies[:3])
        c.details["provider_concentration"] = concentration([e["args"]["provider"] for e in lp])
        c.expect(not bad_ev, "cấu trúc event hợp lệ (đúng pool, độ dài mảng = n_coins)", f"{len(bad_ev)} event lỗi (xem details.invalid_event_samples)")
        c.got("tx_hash", "log_index", "block_number", "provider", "event_type")
        for f in ("token_amounts", "fees", "token_supply", "coin_amount", "token_id"):
            (c.got if any(f in e["args"] for e in lp) else (lambda x: None))(f)
        have, mono, in_win = attach_timestamps(rpc, lp, c, ctx)
        win_start = rpc.get_block(ctx.end_block - used_days * BPD)["timestamp"]  # ts thật của block đầu cửa sổ
        c.expect(bool(have) and mono and all(win_start <= e["timestamp"] <= ctx.end_ts for e in have),
                 "timestamp hợp lệ", "timestamp thiếu/đảo/ngoài cửa sổ")
        # đối chiếu token_supply với totalSupply(LP) tại block (chỉ block chứa đúng 1 event của pool)
        if ctx.archive is None:
            c.lack("đối chiếu token_supply↔LP totalSupply", "cần archive state")
        else:
            all_logs, _, _ = window_logs(ctx, key)
            per_block = Counter(int(lg["blockNumber"], 16) for lg in all_logs)
            cand = [e for e in lp if "token_supply" in e["args"] and per_block.get(e["block"]) == 1][:5]
            rec = []
            for e in cand:
                try:
                    ts = try_uint(ctx.archive, pool["lp"], "totalSupply()", block=e["block"])
                    rec.append(dict(tx=e["tx"], match=ts == e["args"]["token_supply"]))
                except RpcError as ex:
                    rec.append(dict(tx=e["tx"], error=ex.message[:100]))
            c.details["supply_reconcile"] = rec
            if rec:
                c.expect(all(r.get("match") for r in rec), "đối chiếu token_supply↔LP totalSupply", f"không khớp: {rec[:2]}")
            else:
                c.details["supply_reconcile_note"] = "không có event mẫu phù hợp (cần block chỉ có 1 event và có token_supply)"
        if not c.missing:
            c.provide(f"lp:{key}")


# ----------------------------------------------------------------------------- prices
def check_chainlink(ctx, sym):
    is_eth = sym == "ETH"
    feed = cfg.ETH_USD_FEED if is_eth else cfg.TOKENS[sym]["chainlink"]
    want = "ETH/USD" if is_eth else cfg.TOKENS[sym]["chainlink_desc"]
    with Check(ctx, G_GAS if is_eth else G_PEG, f"Chainlink {want} (on-chain)", "latestRoundData / AnswerUpdated / lịch sử") as c:
        rpc = ctx.need(ctx.rpc, "chainlink")
        desc = decode_string(pcall(rpc, feed, "description()"))
        c.expect(re.sub(r"\s+", "", desc).upper() == want.replace("/", "/"), "description khớp feed", f"description()='{desc}' ≠ '{want}'")
        dec = try_uint(rpc, feed, "decimals()")
        c.expect(dec == 8, "decimals=8", f"decimals={dec}")
        r = pcall(rpc, feed, "latestRoundData()")
        rid, ans, started, updated, _ = decode_params(["uint256", "int256", "uint256", "uint256", "uint256"], bytes.fromhex(r[2:]))
        price = ans / 10 ** (dec or 8)
        age = ctx.end_ts - updated
        c.details["latest"] = dict(roundId=rid, price=price, updatedAt=iso(updated), age_hours=round(age / 3600, 2))
        lo, hi = (100, 50000) if is_eth else cfg.PEG_RANGE
        c.expect(lo < price < hi, "price trong khoảng hợp lý", f"price={price}")
        c.expect(0 <= age <= cfg.CHAINLINK_MAX_AGE_S, "updatedAt hợp lệ & không stale", f"updatedAt cách {age/3600:.1f}h")
        c.got("roundId", "answer", "updatedAt")
        agg = try_uint_addr(rpc, feed, "aggregator()")
        c.details["aggregator"], c.details["phaseId"] = agg, try_uint(rpc, feed, "phaseId()")
        if agg:
            logs, info = ctx.need(ctx.logs_rpc, "chainlink logs").get_logs_adaptive(
                agg, [topic0("AnswerUpdated(int256,uint256,uint256)")], ctx.start_block, ctx.end_block)
            evs = []
            for lg in logs:
                (cur, rnd) = int(lg["topics"][1], 16), int(lg["topics"][2], 16)
                cur = cur - (1 << 256) if cur >= 1 << 255 else cur
                evs.append(dict(price=cur / 1e8, round=rnd, updatedAt=int(lg["data"], 16)))
            c.details["answer_updated_events_in_window"] = len(evs)
            c.expect(all(ctx.start_ts - 86400 * 2 <= e["updatedAt"] <= ctx.end_ts and lo < e["price"] < hi for e in evs),
                     "AnswerUpdated hợp lệ", "event có timestamp/giá bất thường")
            c.got("AnswerUpdated(event-driven, không đều theo giờ)")
        else:
            c.lack("aggregator()", "không đọc được aggregator → không lấy được AnswerUpdated")
        if ctx.archive is None:
            c.lack("lịch sử latestRoundData", "cần archive state")
        else:
            for d in (1, 30, 90):
                blk = ctx.end_block - d * BPD
                try:
                    rr = pcall(ctx.archive, feed, "latestRoundData()", block=blk)
                    _, a2, _, u2, _ = decode_params(["uint256", "int256", "uint256", "uint256", "uint256"], bytes.fromhex(rr[2:]))
                    bts = ctx.archive.get_block(blk)["timestamp"]
                    c.expect(a2 > 0 and 0 < u2 <= bts and lo < a2 / 1e8 < hi, f"lịch sử latestRoundData {d}d", f"answer={a2}, updatedAt={u2}")
                except RpcError as e:
                    c.lack(f"lịch sử latestRoundData {d}d", e.message[:150])
        if is_eth:
            if not c.missing:
                ctx.eth_usd = price
                c.provide("eth_usd")
        elif not c.missing:
            c.provide(f"peg:{sym}")


def _series_stats(pts):
    ts = [p[0] for p in pts]
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    return dict(points=len(pts), first=iso(ts[0]), last=iso(ts[-1]), median_gap_s=statistics.median(gaps) if gaps else None,
                max_gap_s=max(gaps) if gaps else None, increasing=all(g > 0 for g in gaps),
                min_price=min(p[1] for p in pts), max_price=max(p[1] for p in pts))


def check_defillama(ctx):
    with Check(ctx, G_PEG, "DefiLlama coins API (chart, period=1h)", "giá theo giờ + độ sâu 90d") as c:
        keys = {s: f"ethereum:{t['address']}" for s, t in cfg.TOKENS.items()}
        span = 24 * ctx.days

        def pull(start, tag):
            r = c.fetch(f"defillama_chart_{tag}", f"{cfg.DEFILLAMA_COINS}/chart/{','.join(keys.values())}",
                        params={"start": start, "span": span, "period": "1h"})
            if not r["ok"]:
                c.http_fail(r, f"chart[{tag}]")
                return None
            return {k.lower(): v for k, v in (r["json"].get("coins") or {}).items()}
        recent, deep = pull(ctx.start_ts, "recent"), pull(ctx.end_ts - 90 * 86400, "depth90d")
        for sym, key in keys.items():
            ok_sym = True
            for tag, data in (("recent", recent), ("90d", deep)):
                if data is None:
                    ok_sym = False
                    continue
                entry = data.get(key.lower())
                if not entry or not entry.get("prices"):
                    c.lack(f"{sym}[{tag}]", "không có dữ liệu cho token")
                    ok_sym = False
                    continue
                pts = [(p["timestamp"], p["price"]) for p in entry["prices"]]
                st = _series_stats(pts)
                c.details[f"{sym}_{tag}"] = dict(st, symbol=entry.get("symbol"), confidence=entry.get("confidence"))
                good = (st["increasing"] and cfg.PEG_RANGE[0] < st["min_price"] and st["max_price"] < cfg.PEG_RANGE[1]
                        and st["points"] >= 0.9 * span and (entry.get("symbol") or "").upper() == sym)
                c.expect(good, f"{sym}[{tag}] giá/timestamp/symbol/đủ điểm", f"{st}")
                ok_sym &= good
            if ok_sym:
                c.provide(f"peg:{sym}")
        c.got("timestamp", "price", "confidence") if recent else None


def check_coingecko(ctx):
    base, headers = cfg.COINGECKO_BASE, {}
    if cfg.COINGECKO_PRO_KEY:
        base, headers = "https://pro-api.coingecko.com/api/v3", {"x-cg-pro-api-key": cfg.COINGECKO_PRO_KEY}
    elif cfg.COINGECKO_DEMO_KEY:
        headers = {"x-cg-demo-api-key": cfg.COINGECKO_DEMO_KEY}
    with Check(ctx, G_PEG, "CoinGecko market_chart/range", "giá USD + độ sâu 90d + độ chi tiết") as c:
        c.details["auth"] = "key" if headers else "không key (rate limit thấp, có thể bị chặn)"
        for sym, t in cfg.TOKENS.items():
            ok_sym = True
            for tag, (a, b) in {"recent": (ctx.start_ts, ctx.end_ts),
                                "90d": (ctx.end_ts - 90 * 86400, ctx.end_ts - int(87.5 * 86400))}.items():
                time.sleep(cfg.COINGECKO_DELAY_S)
                r = c.fetch(f"coingecko_{sym}_{tag}", f"{base}/coins/{t['coingecko_id']}/market_chart/range",
                            params=dict(vs_currency="usd", **{"from": a, "to": b}), headers=headers)
                if not r["ok"]:
                    c.http_fail(r, f"{sym}[{tag}]")
                    ok_sym = False
                    continue
                prices = r["json"].get("prices") or []
                if not prices:
                    c.lack(f"{sym}[{tag}]", "mảng prices rỗng")
                    ok_sym = False
                    continue
                st = _series_stats([(p[0] / 1000, p[1]) for p in prices])
                c.details[f"{sym}_{tag}"] = st
                good = st["increasing"] and cfg.PEG_RANGE[0] < st["min_price"] and st["max_price"] < cfg.PEG_RANGE[1] \
                    and a - 3600 <= prices[0][0] / 1000 and prices[-1][0] / 1000 <= b + 3600
                c.expect(good, f"{sym}[{tag}]", f"{st}")
                if tag == "90d":
                    c.expect(st["median_gap_s"] and st["median_gap_s"] <= 3700, f"{sym} độ phân giải ≤1h ở mốc 90d",
                             f"median_gap={st['median_gap_s']}s")
                    good = good and bool(st["median_gap_s"] and st["median_gap_s"] <= 3700)
                ok_sym &= bool(good)
            if ok_sym:
                c.provide(f"peg:{sym}")


def check_pool_implied_price(ctx, key):
    pool = ctx.pools.get(key)
    with Check(ctx, G_PEG, f"Curve get_dy on-chain [{key}]", "giá ngầm định trong pool (DEX price)") as c:
        if not pool or not pool.get("verified"):
            raise Dependency("pool chưa được xác minh")
        rpc, n = ctx.need(ctx.rpc, "get_dy"), pool["n"]
        prices = {}
        for i in range(n):
            for j in range(n):
                if i != j:
                    dx = 10 ** pool["decimals"][i]
                    dy = None
                    for t in ("int128", "uint256"):  # Curve StableSwap dùng int128 cho chỉ số coin trong get_dy
                        dy = try_uint(rpc, pool["address"], f"get_dy({t},{t},uint256)", i, j, dx)
                        if dy:
                            break
                    prices[f"{pool['symbols'][i]}->{pool['symbols'][j]}"] = (dy / 10 ** pool["decimals"][j]) if dy else None
        c.details["prices_1_unit"] = prices
        c.expect(all(p and 0.9 < p < 1.1 for p in prices.values()), "get_dy(i,j,1 unit) trong 0.9–1.1", str(prices))
        c.provide(f"pool_price:{key}") if not c.missing else None


# ----------------------------------------------------------------------------- gas
def check_gas(ctx):
    with Check(ctx, G_GAS, "Ethereum RPC (feeHistory, receipts)", "base fee / gas used / effective gas price") as c:
        rpc = ctx.need(ctx.rpc, "gas")
        fh = rpc.call("eth_feeHistory", [hex(256), "latest", [25, 50, 75]], save_as="eth_feeHistory")
        c.expect(len(fh.get("baseFeePerGas", [])) == 257 and len(fh.get("reward", [])) == 256 and len(fh.get("gasUsedRatio", [])) == 256,
                 "eth_feeHistory (baseFee, gasUsedRatio, reward p25/50/75)", "độ dài mảng không đúng")
        blk = rpc.get_block(ctx.end_block)
        c.expect(blk["base_fee"] is not None and blk["gas_used"] > 0, "block: baseFeePerGas/gasUsed/gasLimit/timestamp", "thiếu trường")
        c.details["eth_gasPrice_wei"] = int(rpc.call("eth_gasPrice"), 16)
        swaps = ctx.state.get("3pool", {}).get("swap_events") or []
        if not swaps:
            c.lack("receipts của swap tx", "chưa có swap mẫu (check_swaps 3pool lỗi/không có dữ liệu)")
            return
        txs = list(dict.fromkeys(s["tx"] for s in swaps))
        sample = [txs[int(i * len(txs) / 8)] for i in range(min(8, len(txs)))]
        rows = []
        for h in sample:
            rc, tx = rpc.call("eth_getTransactionReceipt", [h]), rpc.call("eth_getTransactionByHash", [h])
            gu, egp = int(rc["gasUsed"], 16), int(rc["effectiveGasPrice"], 16)
            b = rpc.get_block(int(rc["blockNumber"], 16))
            row = dict(tx=h, status=int(rc["status"], 16), gas_used=gu, effective_gas_price=egp, base_fee=b["base_fee"],
                       priority_fee=egp - (b["base_fee"] or 0), fee_wei=gu * egp, fee_eth=gu * egp / 1e18,
                       tx_type=tx.get("type"), block_ts=iso(b["timestamp"]))
            row["fee_usd"] = row["fee_eth"] * ctx.eth_usd if ctx.eth_usd else None
            rows.append(row)
        c.details["sample_tx_fees"] = rows
        c.expect(all(r["gas_used"] > 0 and r["effective_gas_price"] >= (r["base_fee"] or 0) and r["tx_type"] for r in rows),
                 "gasUsed/effectiveGasPrice/type hợp lệ (effective ≥ baseFee)", "dữ liệu receipt bất thường")
        c.got("fee_eth = gasUsed × effectiveGasPrice", "status")
        c.expect(ctx.eth_usd is not None, "ETH/USD để quy đổi phí", "check Chainlink ETH/USD chưa PASS")
        if not c.missing:
            c.provide("gas:eth_mainnet")


# ----------------------------------------------------------------------------- Curve Prices API (đối chiếu, ngoài gate)
def check_curve_prices_openapi(ctx):
    with Check(ctx, G_SWAP, "Curve Prices API openapi.json (ngoài gate)", "liệt kê endpoint thực tế") as c:
        r = c.fetch("curve_prices_openapi", "https://prices.curve.finance/feeds-docs/openapi.json")
        if not r["ok"]:
            c.http_fail(r, "openapi.json")
            return
        paths = list((r["json"].get("paths") or {}))
        c.got("openapi.json", f"{len(paths)} paths")
        c.details["relevant_paths"] = [p for p in paths if re.search(r"liquid|snapshot|trade|ohlc|event", p, re.I)]


def check_curve_prices_trades(ctx, key):
    """Đối chiếu chéo: tx hash swap từ RPC với trades/all của Curve Prices API (schema lấy theo tài liệu công khai)."""
    import datetime as _dt
    pool = ctx.pools.get(key)
    with Check(ctx, G_SWAP, f"Curve Prices API trades/all [{key}] (đối chiếu, ngoài gate)", "đối chiếu với RPC") as c:
        if not pool:
            raise Dependency("chưa có pool")
        rows = []
        for page in (1, 2, 3):
            r = c.fetch(f"curve_prices_trades_{key}_p{page}", f"https://prices.curve.finance/v1/trades/all/ethereum/{pool['address']}",
                        params=dict(per_page=100, page=page))
            if not r["ok"]:
                c.http_fail(r, f"page {page}")
                break
            rows += r["json"].get("data") or []
            c.details["count_total"] = r["json"].get("count")
        if not c.expect(bool(rows), "trades rows", "không có dữ liệu"):
            return
        fields = set().union(*[set(x) for x in rows])
        c.details["fields_seen"] = sorted(fields)
        need = {"transaction_hash", "tokens_sold", "tokens_bought"}
        c.expect(need <= fields, "trường tối thiểu (tx hash, tokens_sold, tokens_bought)", f"thiếu {sorted(need - fields)}")
        rpc_tx = {s["tx"].lower() for s in ctx.state.get(key, {}).get("swap_events", [])}
        if not rpc_tx:
            raise Dependency("chưa có swap từ RPC để đối chiếu")

        def tparse(x):
            try:
                return _dt.datetime.strptime(str(x.get("time"))[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=_dt.timezone.utc).timestamp()
            except ValueError:
                return None
        inwin = [x for x in rows if (tparse(x) or 0) >= ctx.start_ts and (tparse(x) or 0) <= ctx.end_ts + 120]
        c.details["api_rows"], c.details["api_rows_in_window"] = len(rows), len(inwin)
        if inwin:
            hit = sum(1 for x in inwin if str(x.get("transaction_hash", "")).lower() in rpc_tx)
            c.details["match_api_in_rpc"] = f"{hit}/{len(inwin)}"
            c.expect(hit / len(inwin) >= 0.95, "API ⊂ RPC (≥95%)", f"chỉ {hit}/{len(inwin)} tx của API có trong swap RPC")
        else:
            c.lack("đối chiếu", "không parse được 'time' hoặc không có dòng nào trong cửa sổ")
