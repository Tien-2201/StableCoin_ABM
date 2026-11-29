"""Công thức Curve StableSwap (invariant Newton, giống hợp đồng Vyper) – dùng float, đơn vị token 'người đọc'.

Quy ước: `amp` là giá trị trả về bởi A() của pool (classic: A; NG: A() đã chia A_PRECISION). Ann = amp * n.
Mọi số dư đã chuẩn hoá về cùng đơn vị (decimals đã chia) nên rate = 1.
Đây là bản float để mô hình hoá/diễn giải, KHÔNG thay thế get_dy on-chain cho kế toán chính xác từng wei.
"""
from __future__ import annotations


def get_D(xp: list[float], amp: float) -> float:
    n = len(xp)
    S = sum(xp)
    if S == 0:
        return 0.0
    D, Ann = S, amp * n
    for _ in range(255):
        D_P = D
        for x in xp:
            D_P = D_P * D / (x * n)
        Dprev = D
        D = (Ann * S + D_P * n) * D / ((Ann - 1) * D + (n + 1) * D_P)
        if abs(D - Dprev) <= 1e-13 * D:
            break
    return D


def get_y(i: int, j: int, x: float, xp: list[float], amp: float) -> float:
    """Số dư mới của coin j khi số dư coin i bằng x (giữ nguyên invariant D)."""
    n = len(xp)
    D, Ann = get_D(xp, amp), amp * n
    c, S_ = D, 0.0
    for k in range(n):
        if k == j:
            continue
        _x = x if k == i else xp[k]
        S_ += _x
        c = c * D / (_x * n)
    c = c * D / (Ann * n)
    b = S_ + D / Ann
    y = D
    for _ in range(255):
        yp = y
        y = (y * y + c) / (2 * y + b - D)
        if abs(y - yp) <= 1e-13 * y:
            break
    return y


def get_dy(i: int, j: int, dx: float, balances: list[float], amp: float, fee: float = 0.0) -> float:
    """Lượng coin j nhận được khi bán dx coin i; fee là tỷ lệ (vd 0.0001), tính trên đầu ra như Curve."""
    y = get_y(i, j, balances[i] + dx, balances, amp)
    dy = balances[j] - y
    return dy - dy * fee


def marginal_price(i: int, j: int, balances: list[float], amp: float, h: float = 1.0) -> float:
    """Giá biên không phí: số coin j nhận được cho 1 coin i (dy/dx, dx nhỏ)."""
    return get_dy(i, j, h, balances, amp, 0.0) / h


def slippage_bps(i: int, j: int, size: float, balances: list[float], amp: float, fee: float) -> float | None:
    """Chi phí so với giá biên (gồm phí + trượt giá), bps. None nếu lệnh vượt thanh khoản."""
    if size >= balances[j] * 0.999:
        return None
    mid = marginal_price(i, j, balances, amp)
    eff = get_dy(i, j, size, balances, amp, fee) / size
    return (1 - eff / mid) * 1e4
