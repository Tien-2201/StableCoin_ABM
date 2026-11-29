from dataclasses import dataclass, asdict, replace
import json
import numpy as np
import pandas as pd
from . import TOKENS
from .agents import Holder, LiquidityProvider, Arbitrageur
from .data import calibrate
from .stable_swap import Pool, original_formula
from .metrics import imbalance, summarize
from .cache import atomic_csv
from .assessment import assess, assessment_markdown


@dataclass
class Result:
    hourly: pd.DataFrame
    transactions: pd.DataFrame
    metadata: dict

    def export(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        atomic_csv(self.hourly, directory / "hourly.csv")
        atomic_csv(self.transactions, directory / "transactions.csv")
        (directory / "metadata.json").write_text(json.dumps(self.metadata, indent=2, default=str, ensure_ascii=False), "utf-8")
        if "assessment" in self.metadata:
            (directory / "assessment.md").write_text(assessment_markdown(self.metadata["assessment"]), "utf-8")


def run(dataset, cfg, scenario):
    if cfg.start_index + cfg.steps >= len(dataset.states):
        raise ValueError("Selected run needs an initial state and one endpoint for every hourly interval")
    chosen = dataset.states.iloc[cfg.start_index:cfg.start_index + cfg.steps + 1].copy()
    times = pd.DatetimeIndex(chosen.ts_utc)
    if not (np.diff(times.asi8) == 3_600_000_000_000).all():
        raise ValueError("Non-contiguous state grid; choose a complete window")
    market = dataset.market(times)
    historical = market.to_numpy(dtype=float)
    gas = dataset.gas.set_index("ts_utc").reindex(times[:-1]).swap_fee_usd_3pool.to_numpy(dtype=float)
    if not np.isfinite(gas).all() or np.any(gas < 0):
        raise ValueError("Missing/invalid gas estimate; inspect provenance")
    if scenario.name != "baseline" and scenario.shock_step >= cfg.steps:
        raise ValueError("Shock starts outside the simulation horizon")
    calibration = calibrate(dataset, cfg)
    rng = np.random.default_rng(cfg.seed)
    initial = chosen.iloc[0]
    balances = np.array([initial[f"bal_{t}"] for t in TOKENS], dtype=float)
    pool = Pool(balances, initial.A, initial.fee_rate, original_formula(cfg.data_dir))
    initial_prices = historical[0]
    initial_tvl = float(balances @ initial_prices)
    initial_supply, initial_imb = pool.supply, imbalance(balances)
    holders = [Holder(np.full(3, balances.sum() * cfg.holder_wealth_ratio / cfg.holders / 3),
                      cfg.risk_aversion * rng.uniform(0.5, 1.5)) for _ in range(cfg.holders)]
    lps = [LiquidityProvider(balances * cfg.lp_cash_ratio / cfg.lps, pool.supply / cfg.lps,
                             cfg.lp_risk_threshold * rng.uniform(0.6, 1.4)) for _ in range(cfg.lps)]
    arbs = [Arbitrageur(initial_tvl * cfg.arb_capital_ratio / cfg.arbitrageurs) for _ in range(cfg.arbitrageurs)]
    external_tokens = np.zeros(3)

    def total_tokens():
        return pool.balances + np.sum([h.wallet for h in holders], axis=0) + np.sum([lp.wallet for lp in lps], axis=0) + external_tokens

    conserved = total_tokens().copy()
    rows, events = [], []
    previous, previous_fee_yield = historical[0], calibration["hourly_fee_yield"]
    cumulative_flow, cumulative_burn = 0.0, 0.0
    for step in range(cfg.steps):
        # One interval [times[step], times[step+1]); state is endogenous after initialization.
        prices = historical[step].copy()
        prices[scenario.token] *= 1 - scenario.severity(step)
        before = pool.balances.copy()
        step_events, withdrawals, deposits, fees = [], 0.0, 0.0, 0.0
        burned = 0.0

        def lp_event(kind, amounts, agent_id):
            nonlocal withdrawals, deposits
            value = float(amounts @ prices)
            if kind == "lp_withdraw":
                withdrawals += value
            else:
                deposits += value
            event = dict(step=step, ts_utc=times[step + 1], status="SIMULATED", kind=kind,
                         agent_id=agent_id, amount_usd=value)
            event.update({f"amount_{t}": float(amounts[k]) for k, t in enumerate(TOKENS)})
            events.append(event)

        if step == scenario.shock_step and scenario.lp_run > 0:
            for idx, lp in enumerate(lps):
                old_shares = lp.shares
                amount = lp.withdraw(pool, scenario.lp_run)
                burned += old_shares - lp.shares
                lp_event("lp_withdraw", amount, f"LP-{idx}")

        for idx in rng.permutation(len(holders)):
            event = holders[idx].act(pool, prices, previous, rng, calibration, cfg, scenario, step)
            if event:
                event["agent_id"] = f"H-{idx}"
                step_events.append(event)
        for idx in rng.permutation(len(lps)):
            old_shares = lps[idx].shares
            decision = lps[idx].act(pool, prices, rng, calibration, cfg, initial_imb, previous_fee_yield)
            if decision:
                kind, amounts = decision
                burned += max(0, old_shares - lps[idx].shares)
                lp_event(kind, amounts, f"LP-{idx}")
        multiplier = scenario.arb_multiplier if scenario.active(step) else 1.0
        for idx in rng.permutation(len(arbs)):
            event = arbs[idx].act(pool, prices, gas[step] * cfg.arb_gas_multiplier, multiplier)
            if event:
                external_tokens[event["i"]] -= event["dx"]
                external_tokens[event["j"]] += event["dy"]
                event["agent_id"] = f"A-{idx}"
                step_events.append(event)
        for event in step_events:
            fees += event["fee_usd"]
            event.update(step=step, ts_utc=times[step + 1], status="SIMULATED",
                         sold_token=TOKENS[event["i"]], bought_token=TOKENS[event["j"]])
            events.append(event)
        error = float(np.max(np.abs(total_tokens() - conserved)))
        if error > max(1e-5, float(conserved.max()) * 1e-10):
            raise ArithmeticError("Token accounting identity violated")
        if not np.isclose(sum(lp.shares for lp in lps), pool.supply, rtol=1e-10):
            raise ArithmeticError("LP ownership identity violated")
        if any(np.any(a.wallet < -1e-7) for a in [*holders, *lps]):
            raise ArithmeticError("Agent overdraft")
        pool_prices = np.array([prices[0], pool.mid(1, 0) * prices[0], pool.mid(2, 0) * prices[0]])
        net_flow = float((pool.balances - before) @ prices)
        cumulative_flow += net_flow
        cumulative_burn += burned
        arb_events = [e for e in step_events if e["kind"] == "arbitrage"]
        slips = [e["slippage_bps"] for e in step_events]
        row = dict(step=step, ts_utc=times[step + 1], scenario=scenario.name, seed=cfg.seed,
                   status="SIMULATED", pool_tvl_usd=float(pool.balances @ prices),
                   net_capital_flow_usd=net_flow, cumulative_net_flow_usd=cumulative_flow,
                   pool_imbalance=imbalance(pool.balances),
                   liquidity_depletion=1 - float(pool.balances @ initial_prices) / initial_tvl,
                   price_deviation=float(np.abs(pool_prices - 1).max()),
                   relative_mispricing=float(np.abs(pool_prices / prices - 1).max()),
                   mean_slippage_bps=float(np.mean(slips)) if slips else 0.0,
                   lp_withdrawal_usd=withdrawals, lp_deposit_usd=deposits,
                   lp_withdrawal_rate=cumulative_burn / initial_supply,
                   lp_step_withdrawal_rate=burned / initial_supply,
                   arbitrage_volume_usd=sum(e["dx"] * prices[e["i"]] for e in arb_events),
                   arbitrage_profit_usd=sum(e["profit_usd"] for e in arb_events),
                   holder_trades=sum(e["kind"] == "holder" for e in step_events),
                   arbitrage_trades=len(arb_events), fee_revenue_usd=fees, token_accounting_error=error,
                   lp_supply=pool.supply, shock_severity=scenario.severity(step))
        for k, token in enumerate(TOKENS):
            row.update({f"balance_{token}": float(pool.balances[k]),
                        f"flow_{token}": float(pool.balances[k] - before[k]),
                        f"market_{token}": float(prices[k]), f"historical_{token}": float(historical[step, k]),
                        f"pool_price_{token}": float(pool_prices[k]),
                        f"external_net_{token}": float(external_tokens[k]),
                        f"holder_balance_{token}": float(sum(h.wallet[k] for h in holders))})
        rows.append(row)
        previous, previous_fee_yield = prices, fees / max(float(pool.balances @ prices), 1)
    metadata = dict(config=asdict(cfg), scenario=asdict(scenario), calibration=calibration,
                    initial_state_timestamp=str(times[0]), data_window=dataset.window,
                    initial_balances=dict(zip(TOKENS, balances.tolist())),
                    initial_A=float(initial.A), initial_fee=float(initial.fee_rate),
                    initial_state_status=initial.status,
                    input_price_status_counts=dataset.prices.loc[dataset.prices.ts_utc.isin(times), "status"].value_counts().to_dict(),
                    initial_agent_endowments_status="ESTIMATED", result_status="SIMULATED",
                    assumptions=["Exogenous historical external prices with scenario overlays; no feedback to external market.",
                                 "Pool USD prices use external DAI as numeraire; inspect relative_mispricing separately.",
                                 "LP deposits/withdrawals proportional; all fees retained in pool, no admin fee split.",
                                 "External arbitrage venue unlimited depth; capital finite; gas includes external-leg multiplier.",
                                 "A and fee fixed at initial observation; no exact on-chain wei rounding."])
    result = Result(pd.DataFrame(rows), pd.DataFrame(events), metadata)
    result.metadata["summary"] = summarize(result, scenario, cfg)
    result.metadata["assessment"] = assess(result)
    return result


def experiment(dataset, cfg, scenarios, repetitions=3, progress=None):
    if not isinstance(repetitions, int) or not 1 <= repetitions <= 100:
        raise ValueError("Repetitions must be in [1, 100]")
    results, summaries = [], []
    for rep in range(repetitions):
        paired = replace(cfg, seed=cfg.seed + rep)
        for scenario in scenarios:
            result = run(dataset, paired, scenario)
            results.append(result)
            summaries.append(result.metadata["summary"])
            if progress is not None:
                progress(len(results), repetitions * len(scenarios), scenario.name)
    baselines = {r.metadata["config"]["seed"]: r for r in results if r.metadata["scenario"]["name"] == "baseline"}
    for result in results:
        if result.metadata["scenario"]["name"] != "baseline":
            result.metadata["assessment"] = assess(result, baselines.get(result.metadata["config"]["seed"]))
    return results, pd.DataFrame(summaries)
