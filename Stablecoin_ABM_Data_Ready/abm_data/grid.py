"""Lưới giờ UTC và tiện ích chỉ số."""
import time
import numpy as np

HOUR = 3600


def make_grid(days: int, now: float | None = None, start_ts: int | None = None, end_ts: int | None = None) -> list[int]:
    """Lưới giờ UTC. Có thể cố định start/end; nếu không thì lấy days gần nhất."""
    end = int((end_ts if end_ts is not None else (now if now is not None else time.time())) // HOUR * HOUR)
    start = int(start_ts // HOUR * HOUR) if start_ts is not None else end - days * 86400
    if end <= start or (end - start) % HOUR:
        raise ValueError("start/end phải là mốc giờ UTC và end phải sau start")
    return [start + k * HOUR for k in range((end - start) // HOUR + 1)]


def hour_index_of_blocks(block_numbers, hour_blocks) -> np.ndarray:
    """Khoảng giờ k chứa block: hour_blocks[k] < block <= hour_blocks[k+1]; -1 nếu nằm ngoài lưới."""
    b = np.asarray(block_numbers)
    hb = np.asarray(hour_blocks)
    k = np.searchsorted(hb, b, side="left") - 1
    bad = (b <= hb[0]) | (b > hb[-1])
    k = np.where(bad, -1, k)
    return k


class Coverage:
    """Các khoảng block đã lấy THÀNH CÔNG (từ manifest). Dùng để phân biệt 'không có sự kiện' với 'không lấy được'."""

    def __init__(self, ranges):
        r = sorted((int(lo), int(hi)) for lo, hi, st in ranges if st == "ok")
        merged = []
        for lo, hi in r:
            if merged and lo <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        self.m = merged

    def contains(self, lo: int, hi: int) -> bool:
        return any(a <= lo and hi <= b for a, b in self.m)

    def suffix_from(self, head: int):
        """Block nhỏ nhất L sao cho [L, head] được phủ liên tục; None nếu head không được phủ."""
        for a, b in self.m:
            if b >= head:
                return a
        return None
