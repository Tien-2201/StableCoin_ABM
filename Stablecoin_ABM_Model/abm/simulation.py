from dataclasses import dataclass, asdict
import json
import math
import numpy as np
import pandas as pd
from . import TOKENS
from .agents import Holder, LiquidityProvider, Arbitrageur, population_weights
from .data import calibrate
from .stable_swap import Pool, original_formula
from .metrics import imbalance, summarize
from .cache import atomic_csv
from .assessment import assess, assessment_markdown
from .recovery_shock import pool_usd_prices, initial_sell_shock
from .recovery_metrics import coin_metrics
from .confidence import confidence_components, update_confidence, confidence_columns
from .external_market import ExternalMarket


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
        if "coin_metrics" in self.metadata:
            atomic_csv(pd.DataFrame(self.metadata["coin_metrics"]), directory / "coin_metrics.csv")


def run(dataset, cfg, scenario):
    if scenario.shock_step != 0:
        raise ValueError("Pool-recovery experiments apply the scenario at t=0")
    if cfg.start_index + cfg.steps >= len(dataset.states):
        raise ValueError("Selected run needs an initial state and one endpoint for every hourly interval")
    chosen = dataset.states.iloc[cfg.start_index:cfg.start_index + cfg.steps + 1].copy()
    times = pd.DatetimeIndex(chosen.ts_utc)
    if not ((times[1:] - times[:-1]) == np.timedelta64(1, "h")).all():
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
    opening_market = scenario.market_prices(initial_prices, 0)
    initial_tvl = float(balances @ initial_prices)
    initial_supply, initial_imb = pool.supply, imbalance(balances)
    holder_weights, lp_weights, arb_weights = (
        population_weights(count) for count in (cfg.holders, cfg.lps, cfg.arbitrageurs))
    holder_scale = 60 if cfg.start_index == 0 else cfg.holders
    holders = [Holder(np.full(3, balances.sum() * cfg.holder_wealth_ratio * weight / 3),
                      cfg.risk_aversion * rng.uniform(0.5, 1.5), order_scale=holder_scale * weight)
               for _, weight in holder_weights]
    lps = [LiquidityProvider(balances * cfg.lp_cash_ratio * weight, pool.supply * weight,
                             cfg.lp_risk_threshold * rng.uniform(0.6, 1.4), deposit_scale=12 * weight)
           for _, weight in lp_weights]
    arbs = [Arbitrageur(initial_tvl * cfg.arb_capital_ratio * weight, order_scale=4 * weight)
            for _, weight in arb_weights]
    initial_arb_capital = sum(a.cash_usd for a in arbs)
    cumulative_arb_profit = 0.
    confidence = np.ones(3)
    gradual = scenario.shock_pool_price is not None
    sell_budget = initial_tvl if gradual else initial_tvl * scenario.sell_ratio
    remaining_sell_budget = sell_budget
    has_conditions = scenario.market_discount > 0 or (
        cfg.enable_external_market and (scenario.external_access < 1 or scenario.settlement_hours > 0))
    external_tokens = np.zeros(3)

    def total_tokens():
        return pool.balances + np.sum([h.wallet for h in holders], axis=0) + np.sum([lp.wallet for lp in lps], axis=0) + external_tokens

    conserved = total_tokens().copy()
    rows, events = [], []
    previous_fee_yield = calibration["hourly_fee_yield"]
    cumulative_flow, cumulative_burn = 0.0, 0.0
    initial_withdrawals, initial_fees = 0., 0.
    previous = pool_usd_prices(pool, historical[0])
    for idx, lp in enumerate(lps):
        if scenario.lp_run and not gradual:
            old_shares = lp.shares
            amounts = lp.withdraw(pool, scenario.lp_run)
            cumulative_burn += old_shares - lp.shares
            initial_withdrawals += float(amounts @ historical[0])
            events.append(dict(step=-1, elapsed_hours=0., ts_utc=times[0], kind="lp_withdraw", agent_id=f"LP-{idx}",
                               amount_usd=float(amounts @ historical[0]), status="SIMULATED", agent_tier=lp_weights[idx][0],
                               **{f"amount_{t}": float(amounts[k]) for k, t in enumerate(TOKENS)}))
    for event in initial_sell_shock(pool, opening_market, scenario.token, 0. if gradual else sell_budget,
                                    pre_shock_price=initial_prices[scenario.token]):
        external_tokens[event["i"]] -= event["dx"]
        external_tokens[event["j"]] += event["dy"]
        initial_fees += event["fee_usd"]
        event.update(step=-1, elapsed_hours=0., ts_utc=times[0], status="SIMULATED",
                     sold_token=TOKENS[event["i"]], bought_token=TOKENS[event["j"]])
        events.append(event)
    cumulative_flow = float((pool.balances - balances) @ historical[0])
    initial_quotes = initial_prices.copy() if gradual or not (scenario.lp_run or sell_budget) else pool_usd_prices(pool, opening_market)
    initial_components = confidence_components(initial_quotes, pool.balances, balances, initial_prices, cfg,
        scenario.external_access if cfg.enable_external_market and not gradual else 1.,
        scenario.settlement_hours if cfg.enable_external_market and not gradual else 0,
        historical=initial_prices, reference=opening_market)
    initial_snapshot = dict(step=-1, elapsed_hours=0., ts_utc=times[0], pool_tvl_usd=float(pool.balances @ opening_market),
        net_capital_flow_usd=cumulative_flow, cumulative_net_flow_usd=cumulative_flow, pool_imbalance=imbalance(pool.balances),
        liquidity_depletion=1 - float(pool.balances @ initial_prices) / initial_tvl,
        price_deviation=float(np.abs(initial_quotes - 1).max()), relative_mispricing=float(np.abs(initial_quotes / opening_market - 1).max()),
        mean_slippage_bps=0., lp_withdrawal_usd=initial_withdrawals, lp_deposit_usd=0.,
        lp_withdrawal_rate=cumulative_burn / initial_supply, lp_step_withdrawal_rate=cumulative_burn / initial_supply,
        arbitrage_volume_usd=0., arbitrage_profit_usd=0., holder_trades=0, arbitrage_trades=0,
        fee_revenue_usd=initial_fees, token_accounting_error=float(np.max(np.abs(total_tokens() - conserved))),
        lp_supply=pool.supply, shock_severity=float(np.abs(initial_quotes - 1).max()), arb_gap_reduction_bps=0.,
        pre_arb_relative_mispricing=float(np.abs(initial_quotes / opening_market - 1).max()),
        external_capacity_usd=0., external_turnover_usd=0., external_impact_cost_usd=0.,
        arb_available_cash_usd=initial_arb_capital, arb_pending_usd=0., arb_settled_usd=0.,
        arb_capital_accounting_error=0., stress_active=has_conditions and not gradual, support_active=False,
        confidence_enabled=cfg.enable_confidence, external_market_enabled=cfg.enable_external_market,
        **confidence_columns(confidence, initial_components, TOKENS),
        )
    for k, token in enumerate(TOKENS):
        initial_snapshot.update({f"balance_{token}": float(pool.balances[k]), f"flow_{token}": float(pool.balances[k] - balances[k]),
            f"market_{token}": float(opening_market[k]), f"historical_{token}": float(historical[0, k]),
            f"pool_price_{token}": float(initial_quotes[k]), f"external_net_{token}": float(external_tokens[k]),
            f"holder_balance_{token}": float(sum(h.wallet[k] for h in holders))})
    for step in range(cfg.steps):
        # One interval [times[step], times[step+1]); state is endogenous after initialization.
        price_index = step + 1
        prices = scenario.market_prices(historical[price_index], price_index)
        settled_usd = sum(a.settle(step + 1) for a in arbs)
        active = scenario.active(step)
        access = scenario.external_access if active else 1.
        delay = scenario.settlement_hours if active and cfg.enable_external_market else 0
        market_venue = ExternalMarket(prices, initial_tvl * cfg.external_volume_ratio * access, cfg.external_impact_bps,
                                      unlimited=not cfg.enable_external_market)
        before = pool.balances.copy()
        step_events, withdrawals, deposits, fees = [], 0.0, 0.0, 0.0
        burned = 0.0

        def lp_event(kind, amounts, idx):
            nonlocal withdrawals, deposits
            # Use the same historical marks as the observed LP flow comparison.
            value = float(amounts @ historical[step])
            if kind == "lp_withdraw":
                withdrawals += value
            else:
                deposits += value
            event = dict(step=step, elapsed_hours=float(price_index), ts_utc=times[step + 1], status="SIMULATED", kind=kind,
                         agent_id=f"LP-{idx}", agent_tier=lp_weights[idx][0], amount_usd=value)
            event.update({f"amount_{t}": float(amounts[k]) for k, t in enumerate(TOKENS)})
            events.append(event)

        if gradual and price_index <= scenario.ramp_hours and scenario.lp_run:
            fraction = 1 - (1 - scenario.lp_run) ** (1 / scenario.ramp_hours)
            for idx, lp in enumerate(lps):
                old_shares = lp.shares
                amounts = lp.withdraw(pool, fraction)
                burned += old_shares - lp.shares
                lp_event("lp_withdraw", amounts, idx)
        decision_prices = pool_usd_prices(pool, prices)
        components = confidence_components(decision_prices, pool.balances, balances, initial_prices, cfg,
                                           access if cfg.enable_external_market else 1., delay,
                                           historical=historical[price_index], reference=prices)
        if cfg.enable_confidence:
            confidence = update_confidence(confidence, components["target"], cfg.confidence_half_life_hours)
        for idx in rng.permutation(len(holders)):
            event = holders[idx].act(pool, decision_prices, previous, rng, calibration, cfg, scenario, step, confidence,
                                     market_prices=prices)
            if event:
                event["agent_id"] = f"H-{idx}"
                event["agent_tier"] = holder_weights[idx][0]
                step_events.append(event)
        lp_prices = pool_usd_prices(pool, prices)
        for idx in rng.permutation(len(lps)):
            old_shares = lps[idx].shares
            decision = lps[idx].act(pool, lp_prices, rng, calibration, cfg, initial_imb, previous_fee_yield, confidence)
            if decision:
                kind, amounts = decision
                burned += max(0, old_shares - lps[idx].shares)
                lp_event(kind, amounts, idx)
        multiplier = scenario.arb_multiplier
        pre_arb_gap = float(np.abs(pool_usd_prices(pool, prices) / prices - 1).max())
        for idx in rng.permutation(len(arbs)):
            event = arbs[idx].act(pool, prices, gas[step] * cfg.arb_gas_multiplier, multiplier,
                                  market_venue, hour=step + 1, settlement_hours=delay)
            if event:
                external_tokens[event["i"]] -= event["dx"]
                external_tokens[event["j"]] += event["dy"]
                event["agent_id"] = f"A-{idx}"
                event["agent_tier"] = arb_weights[idx][0]
                step_events.append(event)
        if gradual and price_index <= scenario.ramp_hours:
            fraction = price_index / scenario.ramp_hours
            anchor = initial_prices[scenario.token]
            target = anchor + fraction * (scenario.shock_pool_price - anchor)
            for event in initial_sell_shock(pool, prices, scenario.token, remaining_sell_budget,
                                            pre_shock_price=anchor, target_price=target):
                external_tokens[event["i"]] -= event["dx"]
                external_tokens[event["j"]] += event["dy"]
                remaining_sell_budget -= event["input_at_pre_shock_usd"]
                step_events.append(event)
        for event in step_events:
            fees += event["fee_usd"]
            event.update(step=step, ts_utc=times[step + 1], status="SIMULATED",
                         elapsed_hours=float(step + 1),
                         input_usd=float(event["dx"] * prices[event["i"]]),
                         output_usd=float(event["dy"] * prices[event["j"]]),
                         sold_token=TOKENS[event["i"]], bought_token=TOKENS[event["j"]])
            events.append(event)
        error = float(np.max(np.abs(total_tokens() - conserved)))
        if error > max(1e-5, float(conserved.max()) * 1e-10):
            raise ArithmeticError("Token accounting identity violated")
        if not np.isclose(sum(lp.shares for lp in lps), pool.supply, rtol=1e-10):
            raise ArithmeticError("LP ownership identity violated")
        # Reconcile only after the identity passes to avoid accumulated roundoff.
        pool.supply = math.fsum(lp.shares for lp in lps)
        if any(np.any(a.wallet < -1e-7) for a in [*holders, *lps]):
            raise ArithmeticError("Agent overdraft")
        pool_prices = pool_usd_prices(pool, prices)
        net_flow = float((pool.balances - before) @ prices)
        cumulative_flow += net_flow
        cumulative_burn += burned
        arb_events = [e for e in step_events if e["kind"] == "arbitrage"]
        cumulative_arb_profit += sum(e["profit_usd"] for e in arb_events)
        arb_cash = sum(a.cash_usd for a in arbs)
        arb_pending = sum(a.pending_usd for a in arbs)
        capital_error = abs(arb_cash + arb_pending - initial_arb_capital - cumulative_arb_profit)
        if capital_error > max(1e-6, initial_arb_capital * 1e-10) or min(a.cash_usd for a in arbs) < -1e-7:
            raise ArithmeticError("Arbitrage cash/receivable accounting violated")
        slips = [e["slippage_bps"] for e in step_events]
        row = dict(step=step, elapsed_hours=float(step + 1), ts_utc=times[step + 1], scenario=scenario.name, seed=cfg.seed,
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
                   lp_supply=pool.supply, shock_severity=0.,
                   pre_arb_relative_mispricing=pre_arb_gap,
                   arb_gap_reduction_bps=(pre_arb_gap - float(np.abs(pool_prices / prices - 1).max())) * 10000,
                   external_capacity_usd=market_venue.capacity if cfg.enable_external_market else 0., external_turnover_usd=market_venue.used,
                   external_impact_cost_usd=sum(e["external_impact_cost_usd"] for e in arb_events),
                   arb_available_cash_usd=arb_cash, arb_pending_usd=arb_pending, arb_settled_usd=settled_usd,
                   arb_capital_accounting_error=capital_error, stress_active=active and has_conditions, support_active=not active and has_conditions,
                   confidence_enabled=cfg.enable_confidence, external_market_enabled=cfg.enable_external_market,
                   **confidence_columns(confidence, components, TOKENS),
                   )
        for k, token in enumerate(TOKENS):
            row.update({f"balance_{token}": float(pool.balances[k]),
                        f"flow_{token}": float(pool.balances[k] - before[k]),
                        f"market_{token}": float(prices[k]), f"historical_{token}": float(historical[price_index, k]),
                        f"pool_price_{token}": float(pool_prices[k]),
                        f"external_net_{token}": float(external_tokens[k]),
                        f"holder_balance_{token}": float(sum(h.wallet[k] for h in holders))})
        rows.append(row)
        previous, previous_fee_yield = decision_prices, fees / max(float(pool.balances @ prices), 1)
    rows.insert(0, dict(rows[0], **initial_snapshot))
    metadata = dict(config=asdict(cfg), scenario=asdict(scenario), calibration=calibration,
                    initial_state_timestamp=str(times[0]), data_window=dataset.window,
                    initial_balances=dict(zip(TOKENS, balances.tolist())),
                    initial_A=float(initial.A), initial_fee=float(initial.fee_rate),
                    initial_state_status=initial.status,
                    input_price_status_counts=dataset.prices.loc[dataset.prices.ts_utc.isin(times), "status"].value_counts().to_dict(),
                    initial_agent_endowments_status="ESTIMATED", result_status="SIMULATED")
    metadata["agent_population"] = {
        role: {tier: dict(count=sum(label == tier for label, _ in weights),
                          capital_share=math.fsum(weight for label, weight in weights if label == tier))
               for tier in dict.fromkeys(label for label, _ in weights)}
        for role, weights in (("holder", holder_weights), ("lp", lp_weights), ("arbitrageur", arb_weights))
    }
    metadata.update(scenario_parameters_status="ESTIMATED", confidence_status="EXTERNAL_DISCOUNT_MEMORY" if cfg.enable_confidence else "DISABLED",
        initial_sell_budget_usd=sell_budget,
        initial_sell_executed_usd=sum(e["input_at_pre_shock_usd"] for e in events if e["kind"] == "initial_shock"),
        opening_pool_price_usd=float(initial_quotes[scenario.token]),
        confidence_definition="Memory of the scenario reference discount by token. Initial C=1; not a measured belief, default probability or issuer redemption price.",
        confidence_formula="target=clip(reference/historical,0,1); C+= (target-C)*(1-2^(-1/half_life_hours)); Holder and LP use max(spot peg risk,1-C). Other confidence_*_stress columns are diagnostics only.",
        external_execution=("Shared hourly buy+sell turnover capacity, increasing execution costs, matched sales with delayed USD settlement; no issuer redemption model."
                            if cfg.enable_external_market else "Idealized external venue: unlimited execution at scenario market prices, no external impact or settlement delay; pool fee, gas and finite agent capital retained."),
        mechanisms=dict(confidence=cfg.enable_confidence, restricted_external_market=cfg.enable_external_market))
    result = Result(pd.DataFrame(rows), pd.DataFrame(events), metadata)
    result.metadata["summary"] = summarize(result, scenario, cfg)
    result.metadata["coin_metrics"] = coin_metrics(result, cfg, scenario).to_dict("records")
    target_metrics = result.metadata["coin_metrics"][scenario.token]
    result.metadata["summary"].update(recovery_hours=target_metrics["recovery_hours"],
        recovery_censored=target_metrics["recovery_censored"], peg_recovered=target_metrics["recovered"],
        deepest_depeg=target_metrics["deepest_depeg"], hours_outside_peg=target_metrics["hours_outside_peg"],
        recovery_volatility_bps=target_metrics["recovery_volatility_bps"],
        final_price=target_metrics["final_price"], final_abs_deviation=target_metrics["final_abs_deviation"])
    result.metadata["assumptions"] = [
        "Gradual shock presets begin at observed prices and balances. During the ramp, routed sales push the quote towards the hourly target, under a cumulative limit of 100% of pre-shock TVL.",
        "Scenario reference discounts grow during the ramp and halve at the configured rate after support. After the ramp, pool quotes follow transactions, reserves and external prices.",
        "Each coin USD quote is the geometric mean of its marginal quotes against the other two coins valued at external prices.",
        "This measures DEX quote recovery conditional on external liquidity, not an issuer/global-market recovery model.",
        "Discounts, DAI spillover and support timing are scenario assumptions, not estimates from the dataset or a simulation of issuer reserves or the DAI PSM.",
        "LPs adjust towards a finite risk allocation and may return liquidity if risk subsides and their wallet supports proportional deposits.",
        "Arbitrage external sales are matched: delayed receivables lock capital but are not unhedged token inventories. Pending amounts at the horizon are retained.",
        "At t=0 no pre-window flows exist: activity/size priors are ESTIMATED using initial balances, never future observations.",
        "Gradual runs and the control start from the observed prices and balances at hour zero. Every hourly interval has an endpoint."]
    result.metadata["assessment"] = assess(result)
    return result
