import numpy as np


def imbalance(balances):
    return float(np.abs(balances / np.sum(balances) - 1 / 3).sum() / 2)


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
                recovery_hours=None,
                recovery_censored=False,
                max_token_accounting_error=float(f.token_accounting_error.max()))
