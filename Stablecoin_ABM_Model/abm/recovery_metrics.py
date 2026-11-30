"""Peg recovery and final deviation on hourly intervals, including initial state."""
import numpy as np
import pandas as pd
from . import TOKENS


def price_episode(prices, hours, tolerance=0.002, hold_hours=6):
    p, t = np.asarray(prices, float), np.asarray(hours, float)
    if p.ndim != 1 or len(p) != len(t) or len(p) < 2 or not np.isfinite(p).all() or (p <= 0).any():
        raise ValueError("Finite positive prices on a complete time grid required")
    if not np.allclose(np.diff(t), 1) or tolerance < 0 or hold_hours < 1:
        raise ValueError("Hourly grid and valid peg band/confirmation required")
    outside = np.abs(p - 1) > tolerance
    episodes = np.flatnonzero(outside)
    first = int(episodes[0]) if len(episodes) else None
    first_entry = None
    if first is not None:
        for k in range(first + 1, len(p) - hold_hours):
            if not outside[k:k + hold_hours + 1].any():
                first_entry = k
                break
    # A transient return followed by a late depeg is not a successful session.
    settled = len(p) >= hold_hours + 1 and not outside[-hold_hours - 1:].any()
    recovered = first is not None and settled
    entry = int(episodes[-1]) + 1 if recovered else None
    confirmation = entry + hold_hours if entry is not None else None
    end = confirmation if confirmation is not None else len(p) - 1
    interval = p[first:end + 1] if first is not None else []
    returns = np.diff(np.log(interval))
    return dict(eligible=first is not None, recovered=bool(recovered),
                recovery_hours=float(t[entry] - t[first]) if entry is not None else None,
                confirmation_hours=float(t[confirmation] - t[first]) if confirmation is not None else None,
                recovery_censored=first is not None and not recovered,
                observed_wait_hours=float(t[entry] - t[first]) if entry is not None else float(t[-1] - t[first]) if first is not None else None,
                deepest_depeg=max(0., 1 - float(p.min())), max_abs_deviation=float(np.abs(p - 1).max()),
                hours_outside_peg=float(np.sum(outside[:-1] * np.diff(t))),
                recovery_volatility_bps=float(np.std(returns, ddof=1) * 10000) if len(returns) >= 2 else None,
                volatility_censored=first is not None and not recovered,
                final_price=float(p[-1]), final_abs_deviation=float(abs(p[-1] - 1)),
                final_in_peg=bool(not outside[-1]), settled_at_horizon=bool(settled),
                relapsed_after_first_recovery=bool(outside[first_entry + hold_hours + 1:].any()) if first_entry is not None else False)


def coin_metrics(result, cfg, scenario):
    f = result.hourly
    hours = f.elapsed_hours.to_numpy()
    rows = []
    for coin in TOKENS:
        row = price_episode(f[f"pool_price_{coin}"], hours, cfg.recovery_tolerance, cfg.recovery_hours)
        row.update(coin=coin, target_coin=TOKENS[scenario.token], scenario=scenario.name,
                   seed=cfg.seed, status="SIMULATED", is_target=coin == TOKENS[scenario.token],
                   initial_price=float(f[f"pool_price_{coin}"].iloc[0]),
                   initial_balance=float(f[f"balance_{coin}"].iloc[0]),
                   final_balance=float(f[f"balance_{coin}"].iloc[-1]))
        rows.append(row)
    return pd.DataFrame(rows)


def aggregate_sessions(sessions):
    keys = ["scenario", "coin", "is_target"]
    rows = []
    for values, frame in sessions.groupby(keys, sort=False, dropna=False):
        eligible = frame.loc[frame.eligible]
        successes = eligible.loc[eligible.recovered]
        row = dict(zip(keys, values))
        row.update(sessions=len(frame), eligible_sessions=len(eligible), recovered_sessions=len(successes),
                   success_rate=float(len(successes) / len(eligible)) if len(eligible) else None,
                   # Stability includes sessions that never lost peg; these are not called recoveries.
                   end_peg_rate=float(frame.settled_at_horizon.mean()),
                   mean_recovery_hours=float(successes.recovery_hours.mean()) if len(successes) else None,
                   censored_sessions=int(eligible.recovery_censored.sum()),
                   mean_deepest_depeg=float(frame.deepest_depeg.mean()),
                   mean_max_abs_deviation=float(frame.max_abs_deviation.mean()),
                   mean_hours_outside_peg=float(frame.hours_outside_peg.mean()),
                   mean_final_abs_deviation=float(frame.final_abs_deviation.mean()),
                   mean_final_price=float(frame.final_price.mean()))
        rows.append(row)
    return pd.DataFrame(rows)
