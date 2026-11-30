"""External execution shared by all arbitrageurs, with an explicit idealized mode.

Historical prices remain reference mid prices, not unlimited executable prices.
Both buy and sell notionals consume the SAME hourly turnover allowance.
unlimited=True restores historical-mid execution without external impact/caps.
"""
import math


class ExternalMarket:
    def __init__(self, prices, capacity_usd, impact_bps, *, unlimited=False):
        if len(prices) != 3 or not all(math.isfinite(p) and p > 0 for p in prices):
            raise ValueError("Three finite positive reference prices required")
        if not math.isfinite(capacity_usd) or capacity_usd < 0 or not math.isfinite(impact_bps) or impact_bps < 0:
            raise ValueError("Finite nonnegative external capacity and impact required")
        self.prices = prices
        self.capacity = float(capacity_usd)
        self.impact = float(impact_bps) / 10000
        self.used = 0.
        self.unlimited = unlimited
        if unlimited:
            self.impact = 0.

    @property
    def remaining(self):
        if self.unlimited:
            return float("inf")
        return max(0., self.capacity - self.used)

    def quote(self, i, j, dx, dy):
        buy, sell = dx * self.prices[i], dy * self.prices[j]
        volume = buy + sell
        if not all(math.isfinite(x) and x > 0 for x in (dx, dy, volume)):
            return None
        if not self.unlimited and (self.capacity <= 0 or volume > self.remaining * (1 + 1e-12)):
            return None
        impact = 0. if self.unlimited else self.impact * (self.used + volume / 2) / self.capacity
        cost, proceeds = buy * (1 + impact), sell * (1 - impact)
        if proceeds <= 0:
            return None
        return dict(cost=cost, proceeds=proceeds, turnover=volume, impact_cost=buy * impact + sell * impact)

    def execute(self, quote):
        if quote["turnover"] > self.remaining * (1 + 1e-12):
            raise ArithmeticError("External hourly capacity exceeded")
        self.used += quote["turnover"]
