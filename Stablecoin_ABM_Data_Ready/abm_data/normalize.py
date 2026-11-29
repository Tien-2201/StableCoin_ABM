"""Chuẩn hoá swap từ Curve Prices API về cùng schema với sự kiện RPC + kiểm tra nội dung (không chỉ 'có dữ liệu')."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

REQUIRED = ["sold_id", "bought_id", "tokens_sold", "tokens_bought", "block_number", "log_index", "transaction_hash"]


def _ts(x):
    try:
        return int(dt.datetime.strptime(str(x)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
    except ValueError:
        return np.nan


def normalise_curve_trades(df: pd.DataFrame, pool: dict):
    """Trả về (DataFrame chuẩn, danh sách vấn đề). Dòng không hợp lệ bị loại và được ĐẾM trong vấn đề, không sửa ngầm."""
    problems = []
    if df.empty:
        return pd.DataFrame(), ["API trả về 0 dòng"]
    miss = [c for c in REQUIRED if c not in df.columns]
    if miss:
        return pd.DataFrame(), [f"thiếu cột bắt buộc: {miss} (schema API đã đổi?)"]
    n, syms, coins = pool["n"], pool["symbols"], [c.lower() for c in pool["coins"]]
    d = df.copy()
    ts = pd.to_numeric(d["ts"], errors="coerce") if "ts" in d.columns else d["time"].map(_ts)
    out = pd.DataFrame(dict(block=pd.to_numeric(d.block_number, errors="coerce"), tx=d.transaction_hash.astype(str).str.lower(),
                            log_index=pd.to_numeric(d.log_index, errors="coerce"), buyer=d.get("buyer"),
                            sold_id=pd.to_numeric(d.sold_id, errors="coerce"), bought_id=pd.to_numeric(d.bought_id, errors="coerce"),
                            sold_amount=pd.to_numeric(d.tokens_sold, errors="coerce"), bought_amount=pd.to_numeric(d.tokens_bought, errors="coerce"),
                            fee_rate=pd.to_numeric(d["fee"], errors="coerce") if "fee" in d.columns else np.nan, ts=ts))
    bad = (out[["block", "log_index", "sold_id", "bought_id", "sold_amount", "bought_amount", "ts"]].isna().any(axis=1)
           | ~out.sold_id.isin(range(n)) | ~out.bought_id.isin(range(n)) | (out.sold_id == out.bought_id)
           | (out.sold_amount <= 0) | (out.bought_amount <= 0))
    if bad.any():
        problems.append(f"loại {int(bad.sum())}/{len(out)} dòng không hợp lệ (thiếu trường/id sai/số lượng ≤0)")
    out = out[~bad].copy()
    dup = out.duplicated(["tx", "log_index"])
    if dup.any():
        problems.append(f"loại {int(dup.sum())} dòng trùng (tx, log_index)")
    out = out[~dup].copy()
    # đối chiếu danh tính token với sold_id/bought_id (nếu API có cột token)
    for col, idcol in (("token_sold", "sold_id"), ("token_bought", "bought_id")):
        if col in d.columns:
            v = d.loc[out.index, col].astype(str)
            exp_addr = out[idcol].astype(int).map(lambda i: coins[i])
            exp_sym = out[idcol].astype(int).map(lambda i: syms[i].upper())
            ok = (v.str.lower() == exp_addr) | (v.str.upper() == exp_sym)
            if (~ok).mean() > 0.01:
                problems.append(f"{col} không khớp {idcol} ở {(~ok).mean():.1%} dòng → KHÔNG tin ánh xạ coin của API")
    for c in ("block", "log_index", "sold_id", "bought_id", "ts"):
        out[c] = out[c].astype("int64")
    out["ts_method"], out["source"] = "api_time", "curve_prices_api"
    return out.sort_values(["block", "log_index"]).reset_index(drop=True), problems
