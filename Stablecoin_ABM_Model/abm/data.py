from dataclasses import dataclass
from pathlib import Path
import json
import sys
import pandas as pd
import numpy as np
from . import TOKENS
from .cache import normalize, merge_prices, atomic_csv, temporary_workspace


@dataclass
class Dataset:
    states: pd.DataFrame
    prices: pd.DataFrame
    flows: pd.DataFrame
    gas: pd.DataFrame
    audit: pd.DataFrame
    window: dict

    def market(self, times):
        wide = self.prices.pivot(index="ts_utc", columns="token", values="price_usd").reindex(times)
        if wide.reindex(columns=TOKENS).isna().any().any():
            raise ValueError("Missing market prices in selected window; inspect data audit. No silent fill is allowed.")
        return wide.loc[:, list(TOKENS)]


def source_status(origin):
    return "CACHED" if str(origin).startswith("observed") else "ESTIMATED" if str(origin).startswith(("derived", "assumed")) else "MISSING"


def load_data(cfg):
    root = Path(cfg.data_dir) / "data" / "abm30"
    ds = root / "dataset"
    manifest = json.loads((root / "manifest.json").read_text("utf-8"))
    window = manifest["model_dataset_window"]
    start, end = pd.Timestamp(window["start_utc"]), pd.Timestamp(window["end_utc"])
    tables, audits = {}, []
    definitions = {
        "states": ("pool_state_hourly_3pool.csv", ["ts_utc"], ["A", "bal_DAI", "bal_USDC", "bal_USDT", "fee_rate"]),
        "prices": ("prices_hourly.csv", ["ts_utc", "token"], ["price_usd"]),
        "flows": ("flows_hourly_3pool.csv", ["ts_utc"], []),
        "gas": ("gas_hourly.csv", ["ts_utc"], ["swap_fee_usd_3pool"]),
    }
    for name, (filename, keys, numeric) in definitions.items():
        headers = pd.read_csv(ds / filename, nrows=0).columns
        if name == "flows":
            columns = [c for c in headers if c in ("ts_utc", "origin", "origin_lp") or c.startswith(("n_", "vol_sold_", "vol_bought_", "lp_"))]
        else:
            columns = list(dict.fromkeys(keys + numeric + [c for c in ("origin", "source", "A_origin", "swap_fee_origin_3pool") if c in headers]))
        raw = pd.read_csv(ds / filename, usecols=columns)
        clean = normalize(raw, keys, numeric)
        clean = clean.loc[clean.ts_utc.between(start, end)].copy()
        origin = clean.get("origin", clean.get("swap_fee_origin_3pool", pd.Series("missing", index=clean.index)))
        clean["status"] = origin.map(source_status)
        tables[name] = clean
        audits.append({"table": name, "input_rows": len(raw), "valid_rows": len(clean),
                       "rejected_or_outside_window": len(raw) - len(clean), "missing_cells": int(raw.isna().sum().sum())})
    tables["prices"] = tables["prices"].loc[tables["prices"].token.isin(TOKENS)].copy()
    cached_path = Path(cfg.runtime_dir) / "cache" / "prices.csv"
    if cached_path.exists():
        cached = pd.read_csv(cached_path)
        cached["status"] = cached.origin.map(source_status)
        tables["prices"] = merge_prices(tables["prices"], pd.DataFrame())
        cached = normalize(cached, ["ts_utc", "token"], ["price_usd"])
        tables["prices"] = pd.concat([tables["prices"], cached]).drop_duplicates(["ts_utc", "token"], keep="last")
    for name in ("states", "prices", "gas"):
        tables[name] = tables[name].loc[tables[name].status != "MISSING"].copy()
    return Dataset(**tables, audit=pd.DataFrame(audits), window=window)


def refresh_prices(cfg, dataset):
    """Execute the ORIGINAL Collector.prices with its original chunking and params.

    Only the output directory and grid are supplied. Temporary collection artifacts
    never go to the source directory. State/log collection is intentionally not rerun.
    """
    cfg.runtime_dir.mkdir(parents=True, exist_ok=True)
    notes = []
    fresh = pd.DataFrame()
    sys.path.insert(0, str(cfg.data_dir))
    try:
        from abm_data.collect import Collector, Manifest
        from abm_data.derive import align_prices
        from stablecoin_probe.core import Http, RawStore
        start = int(pd.Timestamp(dataset.window["start_utc"]).timestamp())
        end = int(pd.Timestamp(dataset.window["end_utc"]).timestamp())
        with temporary_workspace(cfg.runtime_dir) as temp:
            output = Path(temp)
            man = Manifest(output / "manifest.json")
            collector = Collector(output, 30, [], Http(RawStore(output, "refresh")), None, man,
                                  start_ts=start, end_ts=end)
            collector.prices()
            obs = pd.read_csv(output / "prices_observed.csv")
            al = align_prices(collector.grid, obs)
            rows = []
            for token in TOKENS:
                for k, ts in enumerate(collector.grid):
                    row = al[token].iloc[k]
                    if pd.notna(row.price) and np.isfinite(row.price) and row.price > 0:
                        rows.append(dict(ts_utc=ts, token=token, price_usd=row.price,
                                         origin="observed_api", source=row.source, status="REAL"))
            fresh = pd.DataFrame(rows)
            notes.extend(man.d.get("notes", []))
    except Exception as exc:
        # Do not include API keys or raw URLs from transport exception messages.
        notes.append(f"API refresh failed ({type(exc).__name__}); validated cache retained.")
    finally:
        sys.path.pop(0)
    merged = merge_prices(dataset.prices, fresh)
    # Cache only prices needed by the model, never raw dataset copies or credentials.
    columns = ["ts_utc", "token", "price_usd", "origin", "source", "status"]
    if not fresh.empty:
        atomic_csv(merged.reindex(columns=columns), cfg.runtime_dir / "cache" / "prices.csv")
    dataset.prices = merged
    expected = (int((pd.Timestamp(dataset.window["end_utc"]) - pd.Timestamp(dataset.window["start_utc"])).total_seconds() / 3600) + 1) * 3
    available = merged.loc[merged.token.isin(TOKENS)]
    notes.append(f"Fresh valid prices: {len(fresh)}; available stablecoin hours: {len(available)}/{expected}.")
    return notes


def calibrate(dataset, cfg):
    """Fit activity and order size on observations strictly BEFORE simulation start."""
    start = dataset.states.iloc[cfg.start_index].ts_utc
    if cfg.start_index == 0:
        initial = dataset.states.iloc[0]
        size = float(initial[[f"bal_{t}" for t in TOKENS]].sum()) * cfg.prior_order_size_ratio
        return dict(order_size_tokens=size, holder_activity=cfg.prior_holder_activity,
                    hourly_fee_yield=size * cfg.holders * cfg.prior_holder_activity * initial.fee_rate /
                                     float(initial[[f"bal_{t}" for t in TOKENS]].sum()),
                    calibration_hours=0, calibration_end=None, status="ESTIMATED",
                    method="Explicit initial-state priors; no pre-window observations and no future flows used")
    flows = dataset.flows.loc[(dataset.flows.ts_utc < start) & (dataset.flows.ts_utc >= start - pd.Timedelta(72, unit="h"))]
    flows = flows.loc[flows.origin.astype(str).str.startswith("observed")]
    count_cols = [c for c in flows if c.startswith("n_")]
    vol_cols = [c for c in flows if c.startswith("vol_sold_")]
    if flows.empty or flows[count_cols + vol_cols].isna().any().any():
        raise ValueError("Insufficient observed pre-window swap flows for calibration")
    counts, volumes = flows[count_cols].sum(axis=1), flows[vol_cols].sum(axis=1)
    size = float(volumes.sum() / max(counts.sum(), 1))
    if size <= 0:
        raise ValueError("Calibration has no positive observed swap volume")
    tvl = float(dataset.states.iloc[cfg.start_index][[f"bal_{t}" for t in TOKENS]].sum())
    return dict(order_size_tokens=size, holder_activity=float(min(1.0, counts.mean() / cfg.holders)),
                hourly_fee_yield=float(volumes.mean() * dataset.states.iloc[cfg.start_index].fee_rate / tvl),
                calibration_hours=len(flows), calibration_end=str(flows.ts_utc.max()), status="ESTIMATED")
