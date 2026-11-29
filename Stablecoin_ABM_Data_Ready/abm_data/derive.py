"""Giai đoạn 3: bổ sung dữ liệu thiếu BẰNG CÔNG THỨC từ dữ liệu quan sát, và gắn nhãn nguồn gốc (cột `origin`) cho từng ô.

Nguyên tắc:
  * observed          : đọc trực tiếp.
  * derived_accounting: đồng nhất thức kế toán (số dư pool = số dư neo − dòng Transfer sau đó − offset phí admin cố định).
  * derived_formula   : công thức thị trường (StableSwap: giá biên, trượt giá; phí gas = gas × giá gas × giá ETH; phí swap).
  * derived_interp    : nội suy tuyến tính khoảng trống ngắn (thống kê, KHÔNG phải công thức thị trường).
  * assumed_locf      : giả định giữ nguyên (chỉ khi --allow-assumed).
  * missing           : không có nguồn → để trống. Sự kiện swap/LP KHÔNG thể suy ra bằng công thức; chỉ quan sát hoặc để thiếu.
"""
from __future__ import annotations

import json
from bisect import bisect_right
from itertools import accumulate
from pathlib import Path

import numpy as np
import pandas as pd

from . import settings as S
from .grid import Coverage, hour_index_of_blocks
from .io_utils import load_json, read_csv_safe
from .stableswap import marginal_price, slippage_bps

TOKENS = ["USDC", "USDT", "DAI", "ETH"]


# ============================================================================ GIÁ
def align_prices(grid, obs: pd.DataFrame, tol=S.PRICE_TOL_S):
    """Ghép điểm giá quan sát vào lưới giờ (gần nhất trong ±tol). Trả về dict token -> DataFrame[price, source, dl, cg]."""
    g = pd.DataFrame({"ts": np.asarray(grid, dtype=np.int64)})
    out = {}
    for tok in TOKENS:
        cols = {}
        for src in ("defillama", "coingecko"):
            s = obs[(obs.token == tok) & (obs.source == src)][["ts", "price"]].dropna().sort_values("ts") if not obs.empty else pd.DataFrame()
            if s.empty:
                cols[src] = pd.Series(np.nan, index=g.index)
                continue
            s = s.assign(ts=s.ts.astype(np.int64))
            cols[src] = pd.merge_asof(g, s, on="ts", direction="nearest", tolerance=tol)["price"]
        price = cols["defillama"].copy()
        source = pd.Series(np.where(price.notna(), "defillama", None), index=g.index, dtype=object)
        use_cg = price.isna() & cols["coingecko"].notna()
        price[use_cg] = cols["coingecko"][use_cg]
        source[use_cg] = "coingecko"
        out[tok] = pd.DataFrame(dict(price=price, source=source, dl=cols["defillama"], cg=cols["coingecko"]))
    return out


def build_prices(grid, obs, state_dfs, pools, allow_interp=True, allow_assumed=False, max_gap=S.INTERP_MAX_GAP_H):
    al = align_prices(grid, obs)
    n = len(grid)
    P = {t: al[t]["price"].to_numpy(dtype=float).copy() for t in TOKENS}
    O = {t: np.where(~np.isnan(P[t]), S.O_OBS, S.O_MISSING).astype(object) for t in TOKENS}
    SRC = {t: al[t]["source"].to_numpy(dtype=object).copy() for t in TOKENS}
    # (1) giá chéo từ giá biên của pool: p_X = p_R / m(R→X), m = số X nhận được cho 1 R
    for key, sdf in state_dfs.items():
        syms = pools[key]["symbols"]
        for k in range(n):
            if sdf.empty or sdf.loc[k, "origin"] == S.O_MISSING:
                continue
            bals = [sdf.loc[k, f"bal_{s}"] for s in syms]
            amp = sdf.loc[k, "A"]
            if any(pd.isna(b) for b in bals) or pd.isna(amp):
                continue
            for x, sx in enumerate(syms):
                if not np.isnan(P[sx][k]):
                    continue
                for r, sr in enumerate(syms):
                    if r != x and O[sr][k] == S.O_OBS:
                        m = marginal_price(r, x, bals, float(amp))
                        P[sx][k], O[sx][k], SRC[sx][k] = P[sr][k] / m, S.O_DERIVED_FORMULA, f"pool_cross:{key}:{sr}"
                        break
    # (2) nội suy khoảng trống ngắn có điểm quan sát/dẫn xuất hai phía
    if allow_interp:
        for t in TOKENS:
            known = ~np.isnan(P[t])
            idx = np.flatnonzero(known)
            for a, b in zip(idx[:-1], idx[1:]):
                if 1 < b - a <= max_gap + 1:
                    for k in range(a + 1, b):
                        P[t][k] = P[t][a] + (P[t][b] - P[t][a]) * (k - a) / (b - a)
                        O[t][k], SRC[t][k] = S.O_DERIVED_INTERP, f"interp_{a}_{b}"
    # (3) giả định giữ nguyên – chỉ khi được phép
    if allow_assumed:
        for t in TOKENS:
            s = pd.Series(P[t])
            filled = s.ffill().bfill()
            for k in np.flatnonzero(np.isnan(P[t]) & filled.notna().to_numpy()):
                P[t][k], O[t][k], SRC[t][k] = filled[k], S.O_ASSUMED, "locf"
    rows = []
    for t in TOKENS:
        for k, ts in enumerate(grid):
            rows.append(dict(ts_utc=ts, token=t, price_usd=P[t][k], peg_dev=(P[t][k] - 1.0) if t != "ETH" else np.nan,
                             origin=O[t][k] if not np.isnan(P[t][k]) else S.O_MISSING, source=SRC[t][k],
                             defillama=al[t]["dl"][k], coingecko=al[t]["cg"][k]))
    long = pd.DataFrame(rows)
    long["xsrc_diff"] = (long["defillama"] - long["coingecko"]).abs()
    return long


# ============================================================================ STATE (reserves)
def _reconstruct(pool, transfers: pd.DataFrame, block: int):
    """Số dư ERC20 của pool tại `block` = số dư neo − Σ dòng ròng (block, head]. Trả về list int (raw)."""
    an = pool["anchor"]
    res = []
    for sym, erc in zip(pool["symbols"], an["erc20_raw"]):
        t = pool.setdefault("_tcache", {}).get(sym)
        if t is None:
            sub = transfers[transfers.token == sym].sort_values(["block", "log_index"])
            blocks = sub["block"].astype(np.int64).tolist()
            signed = [(int(a) if d == "in" else -int(a)) for a, d in zip(sub["amount_raw"], sub["direction"])]
            cum = list(accumulate(signed))
            t = pool["_tcache"][sym] = (blocks, cum)
        blocks, cum = t
        i = bisect_right(blocks, block)
        total = cum[-1] if cum else 0
        net_after = total - (cum[i - 1] if i > 0 else 0)
        res.append(int(erc) - net_after)
    return res


def derive_state(key, pool, bm: pd.DataFrame, obs: pd.DataFrame, transfers: pd.DataFrame, ranges: dict, allow_assumed=False):
    amp_scale = float(pool["anchor"].get("amp_scale", 1.0) or 1.0)   # hệ số quy đổi A() tìm được khi kiểm định với get_dy on-chain
    an, n, syms, dec = pool["anchor"], pool["n"], pool["symbols"], pool["decimals"]
    head = an["block"]
    offsets = [int(e) - int(b) for e, b in zip(an["erc20_raw"], an["balances_raw"])]
    covs = [Coverage(ranges.get(f"{key}/transfers/{s}", [])) for s in syms]
    suffix = [c.suffix_from(head) for c in covs]
    cov_from = None if any(x is None for x in suffix) else max(suffix)
    obs_by_ts = {}
    if not obs.empty:
        o = obs.astype(str)
        obs_by_ts = {int(r["ts"]): r for _, r in o.iterrows()}
    rows, val = [], []
    for k, r in enumerate(bm.itertuples()):
        row = dict(ts_utc=int(r.ts), block=int(r.block), pool=key, origin=S.O_MISSING, A=np.nan, A_origin=None)
        for s in syms:
            row[f"bal_{s}"] = np.nan
        derived = None
        if cov_from is not None and not transfers.empty and r.block + 1 >= cov_from:
            rec = _reconstruct(pool, transfers, int(r.block))
            derived = [x - off for x, off in zip(rec, offsets)]
        o = obs_by_ts.get(int(r.ts))
        if o is not None:
            raw = [int(o[f"bal_raw_{i}"]) for i in range(n)]
            for i, s in enumerate(syms):
                row[f"bal_{s}"] = raw[i] / 10 ** dec[i]
            row["origin"] = S.O_OBS
            a = o.get("A")
            if a not in (None, "nan", "None"):
                row["A"], row["A_origin"] = float(a), "observed"
            if derived is not None:
                for i, s in enumerate(syms):
                    val.append(dict(ts_utc=int(r.ts), pool=key, token=s, observed=raw[i] / 10 ** dec[i],
                                    derived=derived[i] / 10 ** dec[i],
                                    rel_err=abs(derived[i] - raw[i]) / max(raw[i], 1)))
        elif derived is not None and all(x > 0 for x in derived):
            for i, s in enumerate(syms):
                row[f"bal_{s}"] = derived[i] / 10 ** dec[i]
            row["origin"] = S.O_DERIVED_ACCT
        elif allow_assumed:
            for i, s in enumerate(syms):
                row[f"bal_{s}"] = int(an["balances_raw"][i]) / 10 ** dec[i]
            row["origin"] = S.O_ASSUMED
        if np.isnan(row["A"]) and an.get("A"):
            row["A"], row["A_origin"] = float(an["A"]), "anchor_assumed_constant"
        if not np.isnan(row["A"]):
            row["A"] = row["A"] * amp_scale
        rows.append(row)
    df = pd.DataFrame(rows)
    fee_rate = (an.get("fee_1e10") or 0) / 1e10
    df["fee_rate"] = fee_rate
    fv = pool.get("formula_validation")
    validated = None if not fv else bool(fv.get("passed") or fv.get("passed_after_scale"))
    return add_pool_metrics(df, syms, fee_rate, validated), pd.DataFrame(val)


def add_pool_metrics(df: pd.DataFrame, syms, fee_rate, validated=None):
    """Công thức StableSwap trên số dư từng giờ: TVL, tỷ trọng, giá biên, độ trượt giá (đều derived_formula)."""
    n = len(syms)
    new = {}
    for i in range(n):
        new[f"share_{syms[i]}"] = np.full(len(df), np.nan)
        for j in range(n):
            if i != j:
                new[f"px_{syms[j]}_per_{syms[i]}"] = np.full(len(df), np.nan)
                for sz in S.SLIPPAGE_SIZES:
                    new[f"slip_bps_{syms[i]}_to_{syms[j]}_{sz}"] = np.full(len(df), np.nan)
    tvl = np.full(len(df), np.nan)
    for k in range(len(df)):
        bals = [df.at[k, f"bal_{s}"] for s in syms]
        amp = df.at[k, "A"]
        if any(pd.isna(b) for b in bals) or pd.isna(amp) or min(bals) <= 0:
            continue
        tot = sum(bals)
        tvl[k] = tot
        for i in range(n):
            new[f"share_{syms[i]}"][k] = bals[i] / tot
            for j in range(n):
                if i == j:
                    continue
                new[f"px_{syms[j]}_per_{syms[i]}"][k] = marginal_price(i, j, bals, float(amp))
                for sz in S.SLIPPAGE_SIZES:
                    v = slippage_bps(i, j, float(sz), bals, float(amp), fee_rate)
                    new[f"slip_bps_{syms[i]}_to_{syms[j]}_{sz}"][k] = np.nan if v is None else v
    df["tvl_tokens"] = tvl
    for c, v in new.items():
        df[c] = v
    label = S.O_DERIVED_FORMULA if validated in (None, True) else S.O_DERIVED_FORMULA + "_unvalidated"
    df["metrics_origin"] = np.where(np.isnan(tvl), S.O_MISSING, label)
    return df


# ============================================================================ FLOWS (swap/LP theo giờ)
def derive_flows(key, pool, bm, swaps: pd.DataFrame, lp: pd.DataFrame, cov: Coverage, cov_api: Coverage | None = None):
    hb, ts = bm.block.to_numpy(), bm.ts.to_numpy()
    K = len(hb) - 1
    syms, fee = pool["symbols"], (pool["anchor"].get("fee_1e10") or 0) / 1e10
    cov_lp = np.array([cov.contains(int(hb[k]) + 1, int(hb[k + 1])) for k in range(K)])          # LP chỉ có từ log RPC
    cov_api_h = np.array([bool(cov_api) and cov_api.contains(int(hb[k]) + 1, int(hb[k + 1])) for k in range(K)])
    covered = cov_lp | cov_api_h                                                                  # swap: RPC hoặc Curve API
    df = pd.DataFrame(dict(ts_utc=ts[:K], pool=key, block_start=hb[:K] + 1, block_end=hb[1:]))
    cols = {}
    n = pool["n"]
    for i in range(n):
        for j in range(n):
            if i != j:
                for pre in ("n", "vol_sold", "vol_bought"):
                    cols[f"{pre}_{syms[i]}_to_{syms[j]}"] = np.zeros(K)
        cols[f"fee_est_{syms[i]}"] = np.zeros(K)
        cols[f"lp_add_amount_{syms[i]}"] = np.zeros(K)
        cols[f"lp_remove_amount_{syms[i]}"] = np.zeros(K)
    for c in ("lp_n_add", "lp_n_remove", "lp_n_remove_one", "lp_n_remove_imbalance"):
        cols[c] = np.zeros(K)
    if not swaps.empty:
        k = hour_index_of_blocks(swaps["block"].to_numpy(), hb)
        fees = swaps["fee_rate"].to_numpy(dtype=float) if "fee_rate" in swaps.columns else np.full(len(swaps), np.nan)
        for kk, sid, bid, sa, ba, fr in zip(k, swaps.sold_id, swaps.bought_id, swaps.sold_amount, swaps.bought_amount, fees):
            if kk < 0:
                continue
            f_used = fr if not np.isnan(fr) else fee      # ưu tiên phí QUAN SÁT của từng giao dịch (pool NG có phí động)
            si, bi = syms[int(sid)], syms[int(bid)]
            cols[f"n_{si}_to_{bi}"][kk] += 1
            cols[f"vol_sold_{si}_to_{bi}"][kk] += sa
            cols[f"vol_bought_{si}_to_{bi}"][kk] += ba
            cols[f"fee_est_{bi}"][kk] += ba * f_used / (1 - f_used) if f_used < 1 else 0  # phí tính trên đầu ra (công thức Curve)
    if not lp.empty:
        k = hour_index_of_blocks(lp["block"].to_numpy(), hb)
        names = {"AddLiquidity": "lp_n_add", "RemoveLiquidity": "lp_n_remove", "RemoveLiquidityOne": "lp_n_remove_one",
                 "RemoveLiquidityImbalance": "lp_n_remove_imbalance"}
        for idx, r in enumerate(lp.to_dict("records")):
            kk = k[idx]
            if kk < 0:
                continue
            cols[names[r["event"]]][kk] += 1
            for i, s in enumerate(syms):
                amt = r.get(f"amount_{s}")
                if amt is not None and not pd.isna(amt):
                    tgt = "lp_add_amount_" if r["event"] == "AddLiquidity" else "lp_remove_amount_"
                    cols[tgt + s][kk] += amt
            if r["event"] == "RemoveLiquidityOne" and not pd.isna(r.get("coin_amount", np.nan)) and not pd.isna(r.get("coin_id", np.nan)):
                cols[f"lp_remove_amount_{syms[int(r['coin_id'])]}"][kk] += r["coin_amount"]
    for c, v in cols.items():
        v = v.astype(float)
        v[~(cov_lp if c.startswith("lp_") else covered)] = np.nan  # KHÔNG phủ → thiếu (NaN), không phải 0
        df[c] = v
    df["origin"] = np.where(cov_lp, S.O_OBS, np.where(cov_api_h, S.O_OBS_API, S.O_MISSING))       # nguồn của cột swap
    df["origin_lp"] = np.where(cov_lp, S.O_OBS, S.O_MISSING)                                       # nguồn của cột LP
    df["fee_est_origin"] = np.where(covered, S.O_DERIVED_FORMULA, S.O_MISSING)
    return df


# ============================================================================ GAS
def derive_gas(bm, prio: pd.DataFrame, prices_long: pd.DataFrame, gas_sample: pd.DataFrame, pool_keys):
    df = pd.DataFrame(dict(ts_utc=bm.ts.to_numpy(), block=bm.block.to_numpy()))
    df["base_fee_gwei"] = pd.to_numeric(bm.base_fee, errors="coerce").to_numpy() / 1e9
    df["gas_used_ratio"] = (pd.to_numeric(bm.gas_used, errors="coerce") / pd.to_numeric(bm.gas_limit, errors="coerce")).to_numpy()
    df["base_fee_origin"] = np.where(df.base_fee_gwei.notna(), S.O_OBS, S.O_MISSING)
    if not prio.empty:
        m = prio.set_index("ts")["prio_p50_wei"]
        df["prio_p50_gwei"] = df.ts_utc.map(m).astype(float) / 1e9
    else:
        df["prio_p50_gwei"] = np.nan
    df["prio_origin"] = np.where(df.prio_p50_gwei.notna(), S.O_OBS, S.O_MISSING)
    samp_prio = np.nan
    if not gas_sample.empty and "priority_wei" in gas_sample.columns:
        g = gas_sample[(gas_sample.status == 1) & (gas_sample.priority_wei >= 0)]
        if len(g):
            samp_prio = float(g.priority_wei.median()) / 1e9      # trung vị toàn kỳ; chỉ là ước lượng thô
            df["prio_sample_n"] = len(g)
    df["prio_used_gwei"] = df.prio_p50_gwei.fillna(samp_prio)
    df["prio_used_origin"] = np.where(df.prio_p50_gwei.notna(), S.O_OBS, np.where(np.isnan(samp_prio), S.O_MISSING, S.O_DERIVED_STAT))
    eth = prices_long[prices_long.token == "ETH"].set_index("ts_utc")
    df["eth_usd"] = df.ts_utc.map(eth["price_usd"])
    df["eth_usd_origin"] = df.ts_utc.map(eth["origin"])
    for key in pool_keys:
        units = np.nan
        if not gas_sample.empty:
            g = gas_sample[(gas_sample.pool == key) & (gas_sample.status == 1)]
            if len(g):
                units = float(g.gas_used.median())
        df[f"swap_gas_units_{key}"] = units
        price_gwei = df.base_fee_gwei + df.prio_used_gwei.fillna(0)
        df[f"swap_fee_usd_{key}"] = units * price_gwei * 1e-9 * df.eth_usd
        ok = df[f"swap_fee_usd_{key}"].notna()
        lab = np.where(df.prio_used_origin == S.O_OBS, S.O_DERIVED_FORMULA,
                       np.where(df.prio_used_origin == S.O_DERIVED_STAT, "derived_stat(priority_from_sample)", "derived_formula(base_fee_only)"))
        df[f"swap_fee_origin_{key}"] = np.where(ok, lab, S.O_MISSING)
    return df


# ============================================================================ ĐIỀU PHỐI
def quality_rows(name, df, origin_col="origin", group_col=None):
    rows = []
    groups = [(None, df)] if group_col is None else list(df.groupby(group_col))
    for g, d in groups:
        vc = d[origin_col].value_counts()
        rows.append(dict(dataset=name, series=g or "", hours=len(d), **{o: int(vc.get(o, 0)) for o in
                         [S.O_OBS, S.O_OBS_API, S.O_DERIVED_ACCT, S.O_DERIVED_FORMULA, S.O_DERIVED_INTERP, S.O_DERIVED_STAT, S.O_ASSUMED, S.O_MISSING]}))
    return rows


def run_derive(out_dir, allow_interp=True, allow_assumed=False, ds_name="dataset"):
    out = Path(out_dir)
    ds = out / ds_name
    ds.mkdir(exist_ok=True)
    man, pools = load_json(out / "manifest.json"), load_json(out / "pools.json")
    if not pools:
        raise RuntimeError("thiếu pools.json – hãy chạy giai đoạn collect trước")
    bm = pd.read_csv(out / "block_map.csv")
    grid = bm.ts.tolist()
    obs_prices = read_csv_safe(out / "prices_observed.csv")
    ranges = man.get("ranges", {})
    qrows, state_dfs, vals = [], {}, []
    for key, pool in pools.items():
        so = read_csv_safe(out / f"state_observed_{key}.csv", dtype=str)
        tr = read_csv_safe(out / f"transfers_{key}.csv", dtype={"amount_raw": str})
        sdf, val = derive_state(key, pool, bm, so, tr, ranges, allow_assumed)
        state_dfs[key] = sdf
        vals.append(val)
    prices = build_prices(grid, obs_prices, state_dfs, pools, allow_interp, allow_assumed)
    for key, sdf in state_dfs.items():  # sau khi có giá chéo, không cần quay lại state (state không phụ thuộc giá)
        sdf.to_csv(ds / f"pool_state_hourly_{key}.csv", index=False)
        qrows += quality_rows(f"pool_state_{key}", sdf)
    prices.to_csv(ds / "prices_hourly.csv", index=False)
    qrows += quality_rows("prices", prices, group_col="token")
    for key, pool in pools.items():
        sw = read_csv_safe(out / f"events_swaps_{key}.csv")
        lp = read_csv_safe(out / f"events_lp_{key}.csv")
        api = read_csv_safe(out / f"events_swaps_api_{key}.csv")
        cov_logs, cov_api = Coverage(ranges.get(f"{key}/logs", [])), Coverage(ranges.get(f"{key}/swaps_api", []))
        if not api.empty:   # chỉ dùng swap API cho block KHÔNG được log RPC phủ → không đếm trùng
            api = api[[not cov_logs.contains(int(b), int(b)) for b in api.block]]
        swaps_all = pd.concat([x for x in (sw.assign(source="rpc_logs") if not sw.empty else sw, api) if not x.empty], ignore_index=True) \
            if (not sw.empty or not api.empty) else pd.DataFrame()
        fl = derive_flows(key, pool, bm, swaps_all, lp, cov_logs, cov_api)
        fl.to_csv(ds / f"flows_hourly_{key}.csv", index=False)
        qrows += quality_rows(f"flows_swaps_{key}", fl)
        qrows += quality_rows(f"flows_lp_{key}", fl, origin_col="origin_lp")
        for name, d in (("swaps", sw), ("lp_events", lp)):
            if not d.empty:
                d.to_csv(ds / f"events_{name}_{key}.csv", index=False)
        ca = out / f"events_swaps_curveapi_{key}.csv"
        if ca.exists() and ca.stat().st_size > 3:
            (ds / f"events_swaps_curveapi_{key}_UNVERIFIED.csv").write_bytes(ca.read_bytes())
    gas = derive_gas(bm, read_csv_safe(out / "gas_priority_observed.csv"), prices, read_csv_safe(out / "swap_gas_sample.csv"), list(pools))
    gas.to_csv(ds / "gas_hourly.csv", index=False)
    qrows.append(dict(dataset="gas", series="base_fee", hours=len(gas), **{o: int((gas.base_fee_origin == o).sum()) for o in [S.O_OBS, S.O_MISSING]}))
    pd.DataFrame(qrows).fillna(0).to_csv(ds / "quality_summary.csv", index=False)
    v = pd.concat([x for x in vals if not x.empty], ignore_index=True) if any(not x.empty for x in vals) else pd.DataFrame()
    if not v.empty:
        v.to_csv(ds / "validation_reserves_derived_vs_observed.csv", index=False)
    _write_provenance(ds, man, pd.DataFrame(qrows).fillna(0), v, allow_interp, allow_assumed, pools)
    return ds


def _write_provenance(ds, man, q, val, allow_interp, allow_assumed, pools=None):
    L = ["# Nguồn gốc & chất lượng dữ liệu (30 ngày, lưới giờ UTC)", "",
         "Mọi bảng đều có cột `origin`. **Mô hình phải lọc hoặc đánh trọng số theo cột này.**", "",
         "| origin | Ý nghĩa |", "|---|---|",
         f"| {S.O_OBS} | đọc trực tiếp từ API/RPC |",
         f"| {S.O_DERIVED_ACCT} | số dư pool dựng lại từ số dư neo & ERC20 Transfer; giả định offset phí admin không đổi (sai số ≤ phí admin tích luỹ trong 30 ngày) |",
         f"| {S.O_DERIVED_FORMULA} | công thức thị trường: StableSwap (giá biên, trượt giá), phí = gas × giá gas × ETH/USD, phí swap trên đầu ra, giá chéo qua giá biên pool |",
         f"| {S.O_DERIVED_INTERP} | nội suy tuyến tính khoảng trống ≤ {S.INTERP_MAX_GAP_H}h (bật: {allow_interp}) |",
         f"| {S.O_ASSUMED} | giả định giữ nguyên (bật --allow-assumed: {allow_assumed}) – KHÔNG dùng để suy luận thực nghiệm |",
         f"| {S.O_OBS_API} | quan sát từ Curve Prices API; độ đầy đủ chỉ được đối chiếu với RPC trên ~8 giờ gần nhất (xem bên dưới) |",
         f"| {S.O_DERIVED_STAT} | ước lượng thống kê từ mẫu receipt (priority fee trung vị toàn kỳ) – thô |",
         f"| derived_formula_unvalidated | công thức StableSwap KHÔNG khớp get_dy on-chain trong ngưỡng {S.FORMULA_TOL_BPS} bps → không dùng cho suy luận |",
         f"| {S.O_MISSING} | không có nguồn; ô để trống |", "",
         "## Không thể suy ra bằng công thức", "",
         "- Từng giao dịch swap và sự kiện LP (ai, khi nào, bao nhiêu): chỉ có thể quan sát; nếu thiếu thì để `missing`.",
         "- Với hàng `flows_*` có `origin=missing`: **không phải 0 hoạt động**, mà là chưa lấy được log của giờ đó.", "",
         "## Tóm tắt chất lượng", "", q.to_markdown(index=False), ""]
    if not val.empty:
        e = val.groupby("token").rel_err.agg(["count", "median", "max"])
        L += ["## Kiểm định: số dư suy ra vs số dư quan sát (cùng giờ)", "", e.to_markdown(), ""]
    L += ["## Kiểm định công thức StableSwap vs get_dy on-chain (tại block neo)", ""]
    for k, p in (pools or {}).items():
        L.append(f"- {k}: {json.dumps(p.get('formula_validation'), ensure_ascii=False)}")
    L += ["", "## Đối chiếu swap Curve API ↔ RPC (~8 giờ gần nhất)", ""]
    for k, p in (man.get("pools") or {}).items():
        L.append(f"- {k}: {json.dumps(p.get('crosscheck_api_vs_rpc'), ensure_ascii=False)}  |  API: {json.dumps(p.get('curve_api_swaps'), ensure_ascii=False)}")
    L += ["", "## Ghi chú thu thập (manifest)", ""] + [f"- {n}" for n in man.get("notes", [])]
    (ds / "provenance.md").write_text("\n".join(L), encoding="utf-8")
