"""Validated row-level API/cache union. No imputation of missing observations."""
from pathlib import Path
import os
import tempfile
from contextlib import contextmanager
import shutil
import uuid
import pandas as pd
import numpy as np


@contextmanager
def temporary_workspace(parent):
    # Python 3.13 TemporaryDirectory creates owner-only Windows ACLs, which
    # can exclude restricted execution tokens. Inherit the runtime directory ACL.
    parent = Path(parent).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / ("work_" + uuid.uuid4().hex)
    path.mkdir(mode=0o777)
    try:
        yield path
    finally:
        resolved = path.resolve()
        if resolved.parent != parent or not resolved.is_relative_to(parent):
            raise ValueError("Refusing cleanup outside runtime directory")
        shutil.rmtree(resolved)


def normalize(frame, keys, numeric):
    frame = frame.copy()
    if frame.empty:
        return frame
    if not set(keys + numeric).issubset(frame):
        raise ValueError("Required columns absent")
    ts = frame.ts_utc
    if pd.api.types.is_datetime64_any_dtype(ts):
        ts = pd.to_datetime(ts, utc=True, errors="coerce")
    elif pd.api.types.is_numeric_dtype(ts):
        ts = pd.to_datetime(ts, unit="s", utc=True, errors="coerce")
    else:
        numeric_ts = pd.to_numeric(ts, errors="coerce")
        ts = pd.to_datetime(ts, utc=True, errors="coerce") if numeric_ts.isna().any() else pd.to_datetime(numeric_ts, unit="s", utc=True, errors="coerce")
    frame["ts_utc"] = ts
    for col in numeric:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    valid = frame[keys].notna().all(axis=1) & np.isfinite(frame[numeric]).all(axis=1)
    for col in numeric:
        valid &= frame[col] >= 0 if col in ("fee_rate", "swap_fee_usd_3pool") else frame[col] > 0
    frame = frame.loc[valid].drop_duplicates(keys, keep="last").sort_values(keys).reset_index(drop=True)
    return frame


def merge_prices(cached, fresh):
    keys, nums = ["ts_utc", "token"], ["price_usd"]
    old = normalize(cached, keys, nums)
    new = normalize(fresh, keys, nums) if not fresh.empty else fresh
    if not new.empty:
        new["status"] = "REAL"
    return pd.concat([old, new], ignore_index=True).drop_duplicates(keys, keep="last").sort_values(keys).reset_index(drop=True)


def atomic_csv(frame, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            frame.to_csv(f, index=False)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
