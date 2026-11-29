from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Scenario:
    name: str = "baseline"
    shock_step: int = 24
    duration: int = 24
    token: int = 1
    depeg: float = 0.0
    lp_run: float = 0.0
    migration: float = 0.0
    arb_multiplier: float = 1.0
    decay_hours: float = 6.0

    def __post_init__(self):
        if not self.name.strip() or self.token not in range(3) or self.shock_step < 0 or self.duration < 1:
            raise ValueError("Invalid scenario timing or token")
        if any(not math.isfinite(v) for v in (self.depeg, self.lp_run, self.migration, self.arb_multiplier, self.decay_hours)):
            raise ValueError("Non-finite shock")
        if not 0 <= self.depeg < 1 or not 0 <= self.lp_run < 1 or not 0 <= self.migration <= 1:
            raise ValueError("Shock fractions outside allowed range")
        if self.arb_multiplier < 0 or self.decay_hours <= 0:
            raise ValueError("Invalid arbitrage multiplier or decay")

    def active(self, step):
        return self.shock_step <= step < self.shock_step + self.duration

    def severity(self, step):
        if step < self.shock_step:
            return 0.0
        elapsed = max(0, step - (self.shock_step + self.duration - 1))
        return self.depeg * math.exp(-elapsed / self.decay_hours)


def presets():
    return {
        "baseline": Scenario(),
        "depeg_1pct": Scenario("depeg_1pct", depeg=0.01),
        "depeg_5pct": Scenario("depeg_5pct", depeg=0.05),
        "depeg_10pct": Scenario("depeg_10pct", depeg=0.10),
        "migration": Scenario("migration", migration=0.8),
        "lp_run_20pct": Scenario("lp_run_20pct", lp_run=0.2),
        "lp_run_50pct": Scenario("lp_run_50pct", lp_run=0.5),
        "arb_strong": Scenario("arb_strong", arb_multiplier=3.0),
        "arb_weak": Scenario("arb_weak", arb_multiplier=0.1),
        "combined": Scenario("combined", depeg=0.05, lp_run=0.4, migration=0.6, arb_multiplier=0.25),
    }
