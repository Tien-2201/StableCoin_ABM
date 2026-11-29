"""Finite portfolios, LP ownership, and profitable arbitrage against an external venue."""
from dataclasses import dataclass
import numpy as np


@dataclass
class Holder:
    wallet: np.ndarray
    risk_aversion: float

    def act(self, pool, prices, previous, rng, calibration, cfg, scenario, step):
        # Expected short-term utility: momentum minus peg risk and pool inventory risk.
        peg_risk = np.abs(prices - 1)
        shares = pool.balances / pool.balances.sum()
        utility = np.log(prices / previous) - self.risk_aversion * (peg_risk + 0.02 * np.maximum(shares - 1 / 3, 0))
        if scenario.active(step):
            utility[scenario.token] -= scenario.migration
        # Always draw the same random variates to preserve paired-seed comparisons.
        draw, jitter, size_draw = rng.random(), rng.normal(0, 0.0003, 3), rng.lognormal(0, 0.5)
        probability = min(1.0, calibration["holder_activity"] + float(peg_risk.max()) * 5 + (scenario.migration if scenario.active(step) else 0))
        if draw > probability:
            return None
        destination = int(np.argmax(utility + jitter))
        owned = np.where(self.wallet > 1e-6, utility, np.inf)
        source = int(np.argmin(owned))
        if source == destination or not np.isfinite(owned[source]):
            return None
        dx = min(self.wallet[source] * 0.2, calibration["order_size_tokens"] * size_draw * (1 + float(peg_risk.max()) * 20), pool.balances[source] * 0.01)
        if dx <= 1e-6:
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

    def withdraw(self, pool, fraction):
        if not 0 <= fraction < 1:
            raise ValueError("Withdrawal fraction must be in [0, 1)")
        burn = self.shares * fraction
        amounts = pool.withdraw(burn)
        self.shares -= burn
        self.wallet += amounts
        return amounts

    def act(self, pool, prices, rng, calibration, cfg, initial_imbalance, previous_fee_yield):
        imbalance = np.abs(pool.balances / pool.balances.sum() - 1 / 3).sum() / 2
        risk = float(np.abs(prices - 1).max()) + max(0, imbalance - initial_imbalance) * 0.05
        draw = rng.random()
        if risk > self.threshold + previous_fee_yield and draw < min(1, risk / max(self.threshold, 1e-6)):
            return "lp_withdraw", self.withdraw(pool, cfg.lp_withdraw_speed)
        expected_yield = 0.5 * calibration["hourly_fee_yield"] + 0.5 * previous_fee_yield
        if expected_yield > cfg.lp_required_yield + risk * 0.001 and draw < 0.2:
            ratio = min(float(np.min(self.wallet / pool.balances)), 0.002)
            if ratio > 1e-12:
                amounts = pool.balances * ratio
                self.shares += pool.deposit(amounts)
                self.wallet -= amounts
                return "lp_deposit", amounts
        return None


@dataclass
class Arbitrageur:
    cash_usd: float

    def act(self, pool, prices, gas, multiplier):
        # External venue buys i, the pool sells j, external venue liquidates j.
        # Capital is recycled only after the completed round trip.
        if multiplier <= 0 or self.cash_usd <= gas:
            return None
        best = None
        for i in range(3):
            # Size against total pool value, not the reserve of the input coin:
            # arbitrage must be able to replenish a nearly exhausted input reserve.
            limit = min((self.cash_usd - gas) / prices[i], float(pool.balances @ prices) * min(0.1, multiplier * 0.02) / prices[i])
            if limit <= 1e-6:
                continue
            for j in range(3):
                if i == j or pool.mid(i, j) * (1 - pool.fee) * prices[j] <= prices[i]:
                    continue
                for dx in np.geomspace(max(1e-8, limit / 1e8), limit, 24):
                    dy = pool.quote(i, j, float(dx))
                    profit = dy * prices[j] - dx * prices[i] - gas
                    if profit > 1e-6 and (best is None or profit > best[0]):
                        best = profit, i, j, float(dx)
        if best is None:
            return None
        profit, i, j, dx = best
        dy, slip, fee = pool.swap(i, j, dx)
        self.cash_usd += profit
        return dict(kind="arbitrage", i=i, j=j, dx=dx, dy=dy, slippage_bps=slip,
                    fee_usd=fee * prices[j], profit_usd=profit)
