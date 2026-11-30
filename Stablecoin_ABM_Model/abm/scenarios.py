from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Scenario:
    name: str = "baseline"
    shock_step: int = 0
    duration: int = 24
    token: int = 1
    sell_ratio: float = 0.0
    lp_run: float = 0.0
    confidence_fall_hours: float = 2.0
    confidence_recovery_hours: float = 24.0
    arb_multiplier: float = 1.0
    external_access: float = 1.0
    settlement_hours: int = 0
    market_discount: float = 0.0
    dai_spillover: float = 0.0
    market_recovery_half_life: float = 8.0
    shock_pool_price: float | None = None
    ramp_hours: int = 6

    def __post_init__(self):
        if not self.name.strip() or type(self.token) is not int or self.token not in range(3) or self.shock_step != 0:
            raise ValueError("Invalid scenario name, timing or token")
        if type(self.duration) is not int or self.duration < 1 or type(self.settlement_hours) is not int or self.settlement_hours < 0:
            raise ValueError("Duration and settlement delay must be whole hours")
        for value in (self.sell_ratio, self.lp_run, self.external_access, self.market_discount, self.dai_spillover):
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError("Scenario fractions must be in [0, 1]")
        if max(self.lp_run, self.sell_ratio, self.market_discount) >= 1:
            raise ValueError("Sell budget, initial LP withdrawal and market discount must be below 100%")
        for value in (self.confidence_fall_hours, self.confidence_recovery_hours, self.market_recovery_half_life):
            if not math.isfinite(value) or value <= 0:
                raise ValueError("Confidence time constants must be positive")
        if not math.isfinite(self.arb_multiplier) or self.arb_multiplier < 0:
            raise ValueError("Invalid arbitrage multiplier")
        if self.shock_pool_price is not None and not 0 < self.shock_pool_price < 1:
            raise ValueError("Shock pool price must be between zero and one USD")
        if type(self.ramp_hours) is not int or self.ramp_hours < 1:
            raise ValueError("Ramp must last at least one whole hour")

    def active(self, step):
        return 0 <= step < self.duration

    def market_prices(self, historical, hour):
        """Scenario reference for external trades. The historical series stays intact."""
        discount = self.market_discount * 2 ** (-max(0, hour - self.duration) / self.market_recovery_half_life)
        if self.shock_pool_price is not None:
            discount *= min(1., hour / self.ramp_hours)
        prices = historical.copy()
        prices[self.token] *= 1 - discount
        if self.token == 1:  # USDC risk also affects DAI through collateral and convertibility.
            prices[0] *= 1 - discount * self.dai_spillover
        return prices


def presets():
    return {
        "mild": Scenario("mild", shock_pool_price=.97, lp_run=.05, external_access=.85, settlement_hours=1,
                         duration=8, market_discount=.03, dai_spillover=.35),
        "moderate": Scenario("moderate", shock_pool_price=.92, lp_run=.15, external_access=.70, settlement_hours=3,
                             duration=24, market_discount=.08, dai_spillover=.60),
        "severe": Scenario("severe", shock_pool_price=.85, lp_run=.30, external_access=.55, settlement_hours=6,
                           duration=42, market_discount=.15, dai_spillover=.85),
    }
