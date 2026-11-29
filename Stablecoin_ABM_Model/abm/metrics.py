import numpy as np


def imbalance(balances):
    return float(np.abs(balances / np.sum(balances) - 1 / 3).sum() / 2)


def recovery_time(frame, scenario, cfg):
    # Recovery means relative pool/external mispricing stays within tolerance.
    # Liquidity recovery is separately visible in depletion and is not implied.
    if scenario.name == "baseline":
        return None
    end = scenario.shock_step + scenario.duration
    if end >= len(frame):
        return None
    ok = frame.relative_mispricing.to_numpy() <= cfg.recovery_tolerance
    for k in range(end, len(frame) - cfg.recovery_hours + 1):
        if ok[k:k + cfg.recovery_hours].all():
            return k - end
    return None


def summarize(result, scenario, cfg):
    f = result.hourly
    return dict(scenario=scenario.name, seed=cfg.seed, status="SIMULATED",
                net_capital_flow_usd=float(f.net_capital_flow_usd.sum()),
                max_imbalance=float(f.pool_imbalance.max()),
                max_liquidity_depletion=float(f.liquidity_depletion.max()),
                max_price_deviation=float(f.price_deviation.max()),
                mean_slippage_bps=float(f.mean_slippage_bps.mean()),
                lp_withdrawal_usd=float(f.lp_withdrawal_usd.sum()),
                lp_withdrawal_rate=float(f.lp_withdrawal_rate.max()),
                arbitrage_volume_usd=float(f.arbitrage_volume_usd.sum()),
                arbitrage_profit_usd=float(f.arbitrage_profit_usd.sum()),
                recovery_hours=recovery_time(f, scenario, cfg),
                recovery_censored=scenario.name != "baseline" and recovery_time(f, scenario, cfg) is None,
                max_token_accounting_error=float(f.token_accounting_error.max()))
