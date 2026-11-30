"""Opening sell orders priced and booked through StableSwap."""
from copy import copy
import numpy as np


def pool_usd_prices(pool, external):
    return np.array([np.exp(np.mean([np.log(pool.mid(i, j) * external[j]) for j in range(3) if j != i])) for i in range(3)])


def initial_sell_shock(pool, external, token, budget_usd, *, pre_shock_price=None, target_price=None):
    if budget_usd <= 0:
        if target_price is not None and pool_usd_prices(pool, external)[token] > target_price + 1e-6:
            raise ValueError("Cannot reach the shock price within the sell limit")
        return []
    events = []
    input_reference = external[token] if pre_shock_price is None else pre_shock_price
    chunks = 128 if target_price is not None else 32
    chunk_size = budget_usd / input_reference / chunks
    if target_price is not None:
        opening_quote = pool_usd_prices(pool, external)[token]
        if opening_quote <= target_price + 1e-6:
            return events
    for _ in range(chunks):
        dx = chunk_size
        options = []
        for j in range(3):
            if j == token:
                continue
            try:
                dy = pool.quote(token, j, dx)
            except (ValueError, ArithmeticError, OverflowError):
                continue
            score = np.log(dy * external[j] / (dx * external[token]))
            options.append((score, j))
        if not options:
            break
        _, j = max(options)
        if target_price is not None:
            trial = copy(pool)

            def quote_after_sale(amount):
                trial.balances = pool.balances.copy()
                trial.balances[token] += amount
                trial.balances[j] -= pool.quote(token, j, amount)
                return pool_usd_prices(trial, external)[token]

            final_order = quote_after_sale(dx) <= target_price
            if final_order:
                low, high = 0., dx
                for _ in range(40):
                    mid = (low + high) / 2
                    if quote_after_sale(mid) > target_price:
                        low = mid
                    else:
                        high = mid
                dx = high
        dy, slip, fee = pool.swap(token, j, dx)
        events.append(dict(kind="initial_shock", i=token, j=j, dx=dx, dy=dy,
            slippage_bps=slip, fee_usd=fee * external[j], profit_usd=0., agent_id="external_shock",
            input_usd=dx * external[token], output_usd=dy * external[j],
            input_at_pre_shock_usd=dx * input_reference))
        if target_price is not None and final_order:
            break
    if target_price is not None and abs(pool_usd_prices(pool, external)[token] - target_price) > 1e-6:
        raise ValueError("Cannot reach the opening price within the opening sell limit")
    return events
