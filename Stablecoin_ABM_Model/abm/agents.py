"""Finite portfolios, LP ownership, and profitable arbitrage against an external venue."""
from dataclasses import dataclass, field
import numpy as np
from .external_market import ExternalMarket
from .confidence import assessed_peg_risk


def population_weights(count):
    """Synthetic tiers. Capital fractions sum to one for each agent role."""
    if count < 3:
        return [("medium", 1 / count)] * count
    whales = max(1, round(count * .05))
    medium = max(1, round(count * .20))
    small = count - whales - medium
    return ([("small", .20 / small)] * small
            + [("medium", .30 / medium)] * medium
            + [("whale", .50 / whales)] * whales)


@dataclass
class Holder:
    wallet: np.ndarray
    risk_aversion: float
    order_scale: float = 1.

    def act(self, pool, prices, previous, rng, calibration, cfg, scenario, step, confidence=None, *, market_prices=None):
        # Expected short-term utility: momentum minus peg risk and pool inventory risk.
        peg_risk = np.abs(prices - 1)
        shares = pool.balances / pool.balances.sum()
        risk = assessed_peg_risk(peg_risk, confidence)
        utility = np.log(prices / previous) - self.risk_aversion * (risk + 0.02 * np.maximum(shares - 1 / 3, 0))
        # Always draw the same random variates to preserve paired-seed comparisons.
        draw, jitter, size_draw = rng.random(), rng.normal(0, 0.0003, 3), rng.lognormal(0, 0.5)
        probability = min(1.0, calibration["holder_activity"] + float(peg_risk.max()) * 5)
        if draw > probability:
            return None
        destination = int(np.argmax(utility + jitter))
        owned = np.where(self.wallet > 1e-6, utility, np.inf)
        source = int(np.argmin(owned))
        if source == destination or not np.isfinite(owned[source]):
            return None
        nominal_size = calibration["order_size_tokens"] * self.order_scale * size_draw
        dx = min(self.wallet[source] * 0.2, nominal_size * (1 + float(peg_risk.max()) * 20), pool.balances[source] * 0.01)
        if dx <= 1e-6:
            return None
        if market_prices is not None:
            # A risk-averse holder accepts a limited execution discount to
            # switch coins. Check the live quote after earlier orders.
            if pool.quote(source, destination, dx) * market_prices[destination] < .99 * dx * market_prices[source]:
                return None
        dy, slip, fee = pool.swap(source, destination, dx)
        self.wallet[source] -= dx
        self.wallet[destination] += dy
        return dict(kind="holder", i=source, j=destination, dx=dx, dy=dy, slippage_bps=slip,
                    fee_usd=fee * prices[destination], profit_usd=0.0)


@dataclass
class LiquidityProvider:
    wallet: np.ndarray
    shares: float
    threshold: float
    deposit_scale: float = 1.
    initial_shares: float = field(init=False)

    def __post_init__(self):
        self.initial_shares = self.shares

    def withdraw(self, pool, fraction):
        if not 0 <= fraction < 1:
            raise ValueError("Withdrawal fraction must be in [0, 1)")
        burn = self.shares * fraction
        amounts = pool.withdraw(burn)
        self.shares -= burn
        self.wallet += amounts
        return amounts

    def act(self, pool, prices, rng, calibration, cfg, initial_imbalance, previous_fee_yield, confidence=None):
        imbalance = np.abs(pool.balances / pool.balances.sum() - 1 / 3).sum() / 2
        risk = float(assessed_peg_risk(np.abs(prices - 1), confidence).max()) + max(0, imbalance - initial_imbalance) * 0.05
        draw = rng.random()
        # Rebalance towards a finite risk allocation instead of exiting at a
        # constant fraction every hour for as long as the same shock persists.
        excess_risk = max(0., risk - self.threshold - previous_fee_yield)
        target = self.initial_shares * (1 - min(.55, excess_risk / .20))
        if excess_risk > 0 and self.shares > target:
            fraction = min(cfg.lp_withdraw_speed, (self.shares - target) / self.shares)
            return "lp_withdraw", self.withdraw(pool, fraction)
        expected_yield = 0.5 * calibration["hourly_fee_yield"] + 0.5 * previous_fee_yield
        if draw < 0.2 and (self.shares < target or (excess_risk == 0 and expected_yield > cfg.lp_required_yield)):
            # Returning LPs still need the correct token mix in their wallets.
            allowance = .15 * (target - self.shares) / pool.supply if self.shares < target else .002 * self.deposit_scale
            ratio = min(float(np.min(self.wallet / pool.balances)), allowance)
            if ratio > 1e-12:
                amounts = pool.balances * ratio
                self.shares += pool.deposit(amounts)
                self.wallet -= amounts
                return "lp_deposit", amounts
        return None


@dataclass
class Arbitrageur:
    cash_usd: float
    pending: list = field(default_factory=list)
    order_scale: float = 1.

    @property
    def pending_usd(self):
        return sum(value for _, value in self.pending)

    def settle(self, hour):
        due = sum(value for when, value in self.pending if when <= hour)
        self.pending = [(when, value) for when, value in self.pending if when > hour]
        self.cash_usd += due
        return due

    def act(self, pool, prices, gas, multiplier, market=None, hour=0, settlement_hours=0):
        # Both external legs are quoted before execution. The sale is matched;
        # a delayed USD receivable is locked capital, not an unhedged token bet.
        if market is None:
            market = ExternalMarket(prices, float(pool.balances @ prices) * .02, 20.)
        if multiplier <= 0 or self.cash_usd <= gas:
            return None
        best = None
        for i in range(3):
            # Size against total pool value, not the reserve of the input coin:
            # arbitrage must be able to replenish a nearly exhausted input reserve.
            limit = min((self.cash_usd - gas) / (prices[i] * (1 + market.impact)),
                        float(pool.balances @ prices) * min(0.1, multiplier * 0.02 * self.order_scale) / prices[i],
                        market.remaining / (2.1 * prices[i]))
            if limit <= 1e-6:
                continue
            for j in range(3):
                if i == j or pool.mid(i, j) * (1 - pool.fee) * prices[j] <= prices[i]:
                    continue
                for dx in np.geomspace(max(1e-8, limit / 1e8), limit, 24):
                    try:
                        dy = pool.quote(i, j, float(dx))
                    except (ValueError, ArithmeticError, OverflowError):
                        continue
                    quote = market.quote(i, j, float(dx), dy)
                    if quote is None or quote["cost"] + gas > self.cash_usd:
                        continue
                    profit = quote["proceeds"] - quote["cost"] - gas
                    if profit > 1e-6 and (best is None or profit > best[0]):
                        best = profit, i, j, float(dx), quote
        if best is None:
            return None
        profit, i, j, dx, quote = best
        dy, slip, fee = pool.swap(i, j, dx)
        market.execute(quote)
        self.cash_usd -= quote["cost"] + gas
        if settlement_hours:
            self.pending.append((hour + settlement_hours, quote["proceeds"]))
        else:
            self.cash_usd += quote["proceeds"]
        return dict(kind="arbitrage", i=i, j=j, dx=dx, dy=dy, slippage_bps=slip,
                    fee_usd=fee * prices[j], profit_usd=profit,
                    external_cost_usd=quote["cost"], external_proceeds_usd=quote["proceeds"],
                    external_impact_cost_usd=quote["impact_cost"], external_turnover_usd=quote["turnover"],
                    gas_usd=gas, settlement_due_hour=hour + settlement_hours)
