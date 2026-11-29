"""Kiểm định công thức StableSwap với get_dy ON-CHAIN và đối chiếu chéo nguồn swap. Hàm thuần (nhận callable) để test được."""
from __future__ import annotations

from .stableswap import get_dy

HYPOTHESES = (1.0, 0.01, 100.0)   # A() có thể là A, A_precise/100 hoặc ngược lại tuỳ phiên bản pool


def formula_check(symbols, decimals, balances_raw, amp, fee_rate, onchain_dy, sizes=(100, 10_000, 100_000), tol_bps=10.0):
    """onchain_dy(i, j, dx_raw) -> dy_raw (int) hoặc None. Trả về (rows, summary)."""
    bal = [b / 10 ** d for b, d in zip(balances_raw, decimals)]
    rows, worst = [], {h: 0.0 for h in HYPOTHESES}
    n = len(bal)
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            for size in sizes:
                if size >= 0.05 * min(bal):
                    continue
                dy_raw = onchain_dy(i, j, int(size * 10 ** decimals[i]))
                if not dy_raw:
                    continue
                dy_chain = dy_raw / 10 ** decimals[j]
                row = dict(sold=symbols[i], bought=symbols[j], size=size, onchain_dy=dy_chain)
                for h in HYPOTHESES:
                    f = get_dy(i, j, float(size), bal, amp * h, fee_rate)
                    e = abs(f - dy_chain) / dy_chain * 1e4
                    row[f"err_bps_x{h}"] = e
                    worst[h] = max(worst[h], e)
                rows.append(row)
    if not rows:
        return rows, dict(checked=0, passed=False, amp_scale=1.0, note="không gọi được get_dy on-chain")
    best = min(worst, key=worst.get)
    passed = worst[1.0] <= tol_bps
    scale = 1.0 if passed else (best if worst[best] <= tol_bps else 1.0)
    return rows, dict(checked=len(rows), passed=passed, max_err_bps=worst[1.0], best_hypothesis=best,
                      max_err_bps_best=worst[best], amp_scale=scale,
                      passed_after_scale=worst[scale] <= tol_bps)


def crosscheck_sets(rpc_keys: set, api_keys: set):
    inter = rpc_keys & api_keys
    return dict(rpc_n=len(rpc_keys), api_n=len(api_keys), matched=len(inter), rpc_only=len(rpc_keys - api_keys),
                api_only=len(api_keys - rpc_keys), match_ratio=(len(inter) / len(rpc_keys)) if rpc_keys else None)
