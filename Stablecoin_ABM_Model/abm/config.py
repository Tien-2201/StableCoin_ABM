from dataclasses import dataclass, fields
from pathlib import Path
import os
import tomllib
import math

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Config:
    data_dir: Path = ROOT.parent / "Stablecoin_ABM_Data_Ready"
    runtime_dir: Path = ROOT / "runtime"
    start_index: int = 72
    steps: int = 120
    seed: int = 42
    holders: int = 60
    lps: int = 12
    arbitrageurs: int = 4
    holder_wealth_ratio: float = 0.20
    lp_cash_ratio: float = 0.05
    arb_capital_ratio: float = 0.02
    risk_aversion: float = 8.0
    lp_risk_threshold: float = 0.008
    lp_withdraw_speed: float = 0.08
    lp_required_yield: float = 0.000001
    arb_gas_multiplier: float = 2.0
    recovery_tolerance: float = 0.002
    recovery_hours: int = 6

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, (int, float)) and not math.isfinite(value):
                raise ValueError(f"Non-finite configuration: {f.name}")
        for key in ("steps", "holders", "lps", "arbitrageurs", "recovery_hours"):
            if not isinstance(getattr(self, key), int) or getattr(self, key) < 1:
                raise ValueError(f"{key} must be a positive integer")
        if self.start_index < 1 or self.seed < 0:
            raise ValueError("start_index >= 1 and seed >= 0 required")
        for key in ("holder_wealth_ratio", "lp_cash_ratio", "arb_capital_ratio", "risk_aversion",
                    "lp_risk_threshold", "lp_required_yield", "arb_gas_multiplier", "recovery_tolerance"):
            if getattr(self, key) < 0:
                raise ValueError(f"{key} must be nonnegative")
        if not 0 <= self.lp_withdraw_speed < 1:
            raise ValueError("lp_withdraw_speed must be in [0, 1)")
        if Path(self.runtime_dir).resolve().is_relative_to(Path(self.data_dir).resolve()):
            raise ValueError("Runtime directory cannot be inside the source data directory")


def load_config(path=None):
    path = Path(path or ROOT / "config.toml").resolve()
    raw = tomllib.loads(path.read_text("utf-8")) if path.exists() else {}
    values = raw.get("model", {})
    paths = raw.get("paths", {})
    for key, env, default in (("data_dir", "STABLECOIN_DATA_DIR", "../Stablecoin_ABM_Data_Ready"),
                              ("runtime_dir", "STABLECOIN_RUNTIME_DIR", "runtime")):
        value = Path(os.getenv(env, paths.get(key, default))).expanduser()
        values[key] = (path.parent / value).resolve() if not value.is_absolute() else value.resolve()
    return Config(**values)
