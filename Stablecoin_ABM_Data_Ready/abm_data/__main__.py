import argparse
import datetime as dt

from stablecoin_probe import config as pcfg
from stablecoin_probe.core import Http, RawStore, Rpc

from .audit import run_audit
from .collect import Collector, Manifest
from .derive import run_derive


def main():
    ap = argparse.ArgumentParser(description="Pipeline 30 ngày: collect → audit → derive")
    ap.add_argument("stage", choices=["collect", "audit", "derive", "all"])
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--start", default=None, help="mốc bắt đầu UTC, ví dụ 2026-10-31T08:00:00Z")
    ap.add_argument("--end", default=None, help="mốc kết thúc UTC, ví dụ 2026-11-29T07:00:00Z")
    ap.add_argument("--out", default="data/abm30")
    ap.add_argument("--usdc-usdt-pool", default=None, help="ghi đè địa chỉ pool USDC/USDT (cần bạn xác nhận)")
    ap.add_argument("--transfers", choices=["auto", "always", "never"], default="auto")
    ap.add_argument("--timestamps", choices=["interp", "exact"], default="interp",
                    help="timestamp từng event: nội suy giữa các block giờ (nhanh) hoặc tra từng block (chậm, chính xác)")
    ap.add_argument("--skip-coingecko", action="store_true")
    ap.add_argument("--timeout", type=int, default=30)
    ap.add_argument("--only", nargs="+", default=None,
                    help="chỉ chạy lại một số bước thu thập (prices gas swap_gas_sample liquidity_api); dùng lại pool/neo đã có")
    ap.add_argument("--no-interp", action="store_true", help="tắt nội suy khoảng trống giá ngắn")
    ap.add_argument("--allow-assumed", action="store_true",
                    help="CHO PHÉP điền giả định (giữ nguyên giá trị gần nhất/số dư neo), gắn nhãn assumed_locf. Chỉ để chạy thử luồng mô hình.")
    a = ap.parse_args()

    if a.stage in ("collect", "all"):
        run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        store = RawStore(a.out, f"raw_api/{run_id}")
        man = Manifest(f"{a.out}/manifest.json")
        col = Collector(a.out, a.days, [Rpc(u, store, timeout=a.timeout) for u in pcfg.ETH_RPC_URLS], Http(store, timeout=a.timeout),
                        store, man, ts_mode=a.timestamps, transfers=a.transfers, skip_coingecko=a.skip_coingecko,
                        usdc_usdt_pool=a.usdc_usdt_pool,
                        start_ts=int(dt.datetime.fromisoformat(a.start.replace("Z", "+00:00")).timestamp()) if a.start else None,
                        end_ts=int(dt.datetime.fromisoformat(a.end.replace("Z", "+00:00")).timestamp()) if a.end else None)
        col.run(only=a.only)
        man.save()
    try:
        if a.stage in ("audit", "all"):
            run_audit(a.out)
        if a.stage in ("derive", "all"):
            ds = run_derive(a.out, allow_interp=not a.no_interp, allow_assumed=a.allow_assumed)
            print(f"Dataset: {ds}  (xem provenance.md)")
    except RuntimeError as e:
        print(f"\n[DỪNG] {e}\nKiểm tra {a.out}/manifest.json để biết bước thu thập nào lỗi (thường: không có RPC khả dụng).")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
