"""Transaction accounting around the original, unmodified StableSwap formula."""
import importlib.util
from functools import lru_cache
import math
import numpy as np


@lru_cache(maxsize=4)
def original_formula(data_dir):
    path = data_dir / "abm_data" / "stableswap.py"
    spec = importlib.util.spec_from_file_location("_source_stableswap", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Pool:
    def __init__(self, balances, amp, fee, formula):
        self.balances = np.array(balances, dtype=float)
        self.amp, self.fee, self.formula = float(amp), float(fee), formula
        if self.balances.shape != (3,) or not np.all(np.isfinite(self.balances)) or np.any(self.balances <= 0):
            raise ValueError("Three finite positive normalized token balances required")
        if not math.isfinite(self.amp) or self.amp <= 0 or not 0 <= self.fee < 1:
            raise ValueError("Invalid amplification or fee")
        self.supply = self.invariant()

    def invariant(self):
        return self.formula.get_D(self.balances.tolist(), self.amp)

    def quote(self, i, j, dx, fee=True):
        if i not in range(3) or j not in range(3) or i == j or not math.isfinite(dx) or dx <= 0:
            raise ValueError("Invalid swap")
        dy = self.formula.get_dy(i, j, dx, self.balances.tolist(), self.amp, self.fee if fee else 0)
        if not math.isfinite(dy) or dy <= 0 or dy >= self.balances[j]:
            raise ValueError("Invalid output / insufficient liquidity")
        return dy

    def mid(self, i, j):
        h = max(1e-8, self.balances[i] * 1e-6)
        return self.quote(i, j, h, fee=False) / h

    def swap(self, i, j, dx):
        mid = self.mid(i, j)
        dy = self.quote(i, j, dx)
        fee_tokens = self.quote(i, j, dx, fee=False) - dy
        self.balances[i] += dx
        self.balances[j] -= dy
        return dy, (1 - dy / dx / mid) * 10000, fee_tokens

    def withdraw(self, shares):
        if not math.isfinite(shares) or not 0 <= shares < self.supply:
            raise ValueError("Invalid LP burn")
        amounts = self.balances * (shares / self.supply)
        self.balances -= amounts
        self.supply -= shares
        return amounts

    def deposit(self, amounts):
        amounts = np.asarray(amounts, dtype=float)
        if amounts.shape != (3,) or np.any(~np.isfinite(amounts)) or np.any(amounts < 0):
            raise ValueError("Invalid deposit")
        fractions = amounts / self.balances
        if not np.allclose(fractions, fractions[0], rtol=1e-8, atol=1e-12):
            raise ValueError("This model supports proportional deposits only")
        minted = self.supply * fractions[0]
        self.balances += amounts
        self.supply += minted
        return minted
