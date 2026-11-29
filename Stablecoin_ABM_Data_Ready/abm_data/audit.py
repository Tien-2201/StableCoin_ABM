"""Giai đoạn 2: kiểm tra còn thiếu gì. Chạy bước dẫn xuất ở chế độ NGHIÊM (không nội suy, không giả định) vào thư mục tạm
để đếm: quan sát được bao nhiêu giờ, suy ra được bao nhiêu bằng công thức/kế toán, còn thiếu bao nhiêu và vì sao."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .derive import run_derive
from .io_utils import load_json

PLAN = {
    "prices": "thiếu → giá chéo qua giá biên pool (nếu có reserves) → nội suy ≤6h (derived_interp); còn lại để trống",
    "pool_state": "thiếu → cần archive state HOẶC Transfer logs 30 ngày (dựng lại từ số dư neo); không có thì để trống",
    "flows": "swap: log RPC hoặc Curve Prices API (observed_api); LP: chỉ log RPC. KHÔNG thể suy ra bằng công thức",
    "gas": "base fee từ header block; priority fee cần eth_feeHistory lịch sử; thiếu → phí tính theo base fee và gắn cờ",
}


def run_audit(out_dir):
    out = Path(out_dir)
    ds = run_derive(out, allow_interp=False, allow_assumed=False, ds_name="audit_strict")
    q = pd.read_csv(ds / "quality_summary.csv")
    man = load_json(out / "manifest.json")
    rows = []
    for r in q.to_dict("records"):
        hrs = int(r["hours"])
        derived = int(r.get("derived_accounting", 0) + r.get("derived_formula", 0) + r.get("derived_stat", 0))
        kind = next((k for k in PLAN if str(r["dataset"]).startswith(k)), "")
        rows.append(dict(dataset=r["dataset"], series=r["series"] or "—", hours=hrs, observed=int(r.get("observed", 0) + r.get("observed_api", 0)),
                         derived_by_formula_or_accounting=derived, missing=int(r.get("missing", 0)),
                         plan_or_cause=PLAN.get(kind, "")))
    df = pd.DataFrame(rows)
    sel, steps = man.get("selected", {}), man.get("steps", {})
    L = ["# Kiểm tra dữ liệu còn thiếu (30 ngày, lưới giờ UTC)", "",
         f"- Endpoint chọn: main=`{sel.get('main')}`, logs=`{sel.get('logs')}`, archive state=`{sel.get('state_archive')}`", "",
         "## Trạng thái từng bước thu thập", "", "| Bước | Trạng thái | Chi tiết |", "|---|---|---|"]
    for k, v in steps.items():
        L.append(f"| {k} | {v.get('status')} | {v.get('error') or v.get('reason') or ''} |")
    L += ["", "## Độ phủ (chế độ nghiêm: chưa nội suy/giả định)", "", df.to_markdown(index=False), "",
          "## Năng lực endpoint", "", "| host | chain | fresh | header 30d | logs 30d | span | state 30d |", "|---|---|---|---|---|---|---|"]
    for c in man.get("endpoints", []):
        L.append(f"| {c['host']} | {c['chain_ok']} | {c['fresh']} | {c['header_depth']} | {c['logs_depth']} | {c['max_logs_span_at_depth']} | {c['state_depth']} |")
    L += ["", "## Ghi chú", ""] + [f"- {n}" for n in man.get("notes", [])]
    (out / "gap_audit.md").write_text("\n".join(L), encoding="utf-8")
    df.to_csv(out / "gap_audit.csv", index=False)
    print("\n".join(L[:60]))
    return df
