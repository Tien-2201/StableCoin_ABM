"""Tham số pipeline 30 ngày."""
# Pool USDC/USDT: được chọn từ kết quả probe 2026-11-28 (Curve API, TVL cao nhất trong các pool chỉ gồm USDC+USDT).
# CHỜ NGƯỜI DÙNG XÁC NHẬN; có thể ghi đè bằng --usdc-usdt-pool hoặc biến môi trường CURVE_USDC_USDT_POOL.
DEFAULT_USDC_USDT_POOL = "0x4f493b7de8aac7d55f71853688b1f7c8f0243c85"

SLIPPAGE_SIZES = [10_000, 100_000, 1_000_000]   # kích thước lệnh (đơn vị token ≈ USD) để tính độ trượt giá theo công thức
PRICE_TOL_S = 1800            # ghép điểm giá quan sát vào lưới giờ nếu lệch ≤ 30 phút
INTERP_MAX_GAP_H = 6          # chỉ nội suy khoảng trống giá ≤ 6 giờ (có điểm quan sát hai phía)
HOURLY_FLOW_PREFIX = "flows"

# Nhãn nguồn gốc dữ liệu (cột `origin`) – mô hình PHẢI lọc/ trọng số theo cột này
O_OBS = "observed"                 # đọc trực tiếp từ nguồn
O_DERIVED_EXACT = "derived_exact"  # suy ra từ dữ liệu quan sát bằng đồng nhất thức/kế toán (sai số ~0)
O_DERIVED_ACCT = "derived_accounting"  # suy ra từ đồng nhất thức kế toán (vd. số dư = số dư neo − dòng tiền Transfer) + giả định nhỏ được ghi rõ
O_DERIVED_FORMULA = "derived_formula"  # tính bằng công thức thị trường từ đầu vào quan sát (AMM, phí gas...)
O_DERIVED_INTERP = "derived_interp"    # nội suy tuyến tính khoảng trống ngắn (thống kê, KHÔNG phải công thức thị trường)
O_ASSUMED = "assumed_locf"         # giả định giữ giá trị gần nhất; chỉ khi bật --allow-assumed
O_MISSING = "missing"

O_OBS_API = "observed_api"           # quan sát từ Curve Prices API (độ đầy đủ chỉ được đối chiếu một phần với RPC)
O_DERIVED_STAT = "derived_stat"      # ước lượng thống kê từ mẫu quan sát (vd. priority fee trung vị từ receipt)
FORMULA_TOL_BPS = 10.0               # sai lệch tối đa công thức StableSwap so với get_dy on-chain
GAS_SAMPLES = 40                     # số tx swap lấy mẫu receipt mỗi pool
API_CROSSCHECK_BLOCKS = 2400         # đối chiếu API↔RPC trên ~8 giờ gần nhất
GAS_SAMPLE_MAX_SECONDS = 300            # ngân sách thời gian cho bước lấy receipt mẫu
