# Nguồn gốc & chất lượng dữ liệu (30 ngày, lưới giờ UTC)

Mọi bảng đều có cột `origin`. **Mô hình phải lọc hoặc đánh trọng số theo cột này.**

| origin | Ý nghĩa |
|---|---|
| observed | đọc trực tiếp từ API/RPC |
| derived_accounting | số dư pool dựng lại từ số dư neo & ERC20 Transfer; giả định offset phí admin không đổi (sai số ≤ phí admin tích luỹ trong 30 ngày) |
| derived_formula | công thức thị trường: StableSwap (giá biên, trượt giá), phí = gas × giá gas × ETH/USD, phí swap trên đầu ra, giá chéo qua giá biên pool |
| derived_interp | nội suy tuyến tính khoảng trống ≤ 6h (bật: True) |
| assumed_locf | giả định giữ nguyên (bật --allow-assumed: False) – KHÔNG dùng để suy luận thực nghiệm |
| observed_api | quan sát từ Curve Prices API; độ đầy đủ chỉ được đối chiếu với RPC trên ~8 giờ gần nhất (xem bên dưới) |
| derived_stat | ước lượng thống kê từ mẫu receipt (priority fee trung vị toàn kỳ) – thô |
| derived_formula_unvalidated | công thức StableSwap KHÔNG khớp get_dy on-chain trong ngưỡng 10.0 bps → không dùng cho suy luận |
| missing | không có nguồn; ô để trống |

## Không thể suy ra bằng công thức

- Từng giao dịch swap và sự kiện LP (ai, khi nào, bao nhiêu): chỉ có thể quan sát; nếu thiếu thì để `missing`.
- Với hàng `flows_*` có `origin=missing`: **không phải 0 hoạt động**, mà là chưa lấy được log của giờ đó.

## Tóm tắt chất lượng

| dataset               | series   |   hours |   observed |   observed_api |   derived_accounting |   derived_formula |   derived_interp |   derived_stat |   assumed_locf |   missing |
|:----------------------|:---------|--------:|-----------:|---------------:|---------------------:|------------------:|-----------------:|---------------:|---------------:|----------:|
| pool_state_3pool      |          |     696 |        696 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| pool_state_usdc_usdt  |          |     696 |        696 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| prices                | DAI      |     696 |        696 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| prices                | ETH      |     696 |        696 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| prices                | USDC     |     696 |        696 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| prices                | USDT     |     696 |        696 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| flows_swaps_3pool     |          |     695 |        695 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| flows_lp_3pool        |          |     695 |        695 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| flows_swaps_usdc_usdt |          |     695 |        695 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| flows_lp_usdc_usdt    |          |     695 |        695 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |
| gas                   | base_fee |     696 |        696 |              0 |                    0 |                 0 |                0 |              0 |              0 |         0 |

## Kiểm định công thức StableSwap vs get_dy on-chain (tại block neo)

- 3pool: {"checked": 18, "passed": true, "max_err_bps": 8.580544647469056e-05, "best_hypothesis": 1.0, "max_err_bps_best": 8.580544647469056e-05, "amp_scale": 1.0, "passed_after_scale": true}
- usdc_usdt: {"checked": 4, "passed": true, "max_err_bps": 0.11057438003178306, "best_hypothesis": 1.0, "max_err_bps_best": 0.11057438003178306, "amp_scale": 1.0, "passed_after_scale": true}

## Đối chiếu swap Curve API ↔ RPC (~8 giờ gần nhất)

- 3pool: null  |  API: null
- usdc_usdt: null  |  API: null

## Ghi chú thu thập (manifest)

- Không endpoint nào đọc được logs ở độ sâu 30 ngày → events/transfers từ RPC sẽ thiếu.
- Không endpoint archive state → reserves theo giờ sẽ phải suy ra từ Transfer logs (nếu có).
- DefiLlama chunk 2026-10-29T16:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-05T16:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-12T16:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-19T16:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-26T16:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- [3pool] swaps lấy từ Curve Prices API (không có sold_id/bought_id đã chuẩn hoá; LP events KHÔNG có nguồn thay thế).
- [usdc_usdt] swaps lấy từ Curve Prices API (không có sold_id/bought_id đã chuẩn hoá; LP events KHÔNG có nguồn thay thế).
- Không endpoint nào đọc được logs ở độ sâu 30 ngày → events/transfers từ RPC sẽ thiếu.
- Không endpoint archive state → reserves theo giờ sẽ phải suy ra từ Transfer logs (nếu có).
- DefiLlama chunk 2026-10-29T17:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-05T17:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-12T17:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-19T17:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- DefiLlama chunk 2026-11-26T17:00:00Z: HTTP 400: {"message":"Requested 672 data points exceeds the maximum of 500."}
- [3pool] swaps lấy từ Curve Prices API (không có sold_id/bought_id đã chuẩn hoá; LP events KHÔNG có nguồn thay thế).
- [usdc_usdt] swaps lấy từ Curve Prices API (không có sold_id/bought_id đã chuẩn hoá; LP events KHÔNG có nguồn thay thế).
- rpc.ankr.com: URL thiếu/sai khoá API (ví dụ Alchemy cần https://eth-mainnet.g.alchemy.com/v2/<KEY>)
- eth_feeHistory không có dữ liệu ở block cũ → priority fee sẽ được ước lượng từ receipt mẫu (derived_stat)
- rpc.ankr.com: URL thiếu/sai khoá API (ví dụ Alchemy cần https://eth-mainnet.g.alchemy.com/v2/<KEY>)
- rpc.ankr.com: URL thiếu/sai khoá API (ví dụ Alchemy cần https://eth-mainnet.g.alchemy.com/v2/<KEY>)
- eth_feeHistory không có dữ liệu ở block cũ → priority fee sẽ được ước lượng từ receipt mẫu (derived_stat)
- [3pool] Curve API swaps: loại 1 dòng trùng (tx, log_index)
- [3pool] Curve API swaps: token_sold không khớp sold_id ở 100.0% dòng → KHÔNG tin ánh xạ coin của API
- [3pool] Curve API swaps: token_bought không khớp bought_id ở 100.0% dòng → KHÔNG tin ánh xạ coin của API
- [usdc_usdt] Curve API swaps: token_sold không khớp sold_id ở 100.0% dòng → KHÔNG tin ánh xạ coin của API
- [usdc_usdt] Curve API swaps: token_bought không khớp bought_id ở 100.0% dòng → KHÔNG tin ánh xạ coin của API
- rpc.ankr.com: URL thiếu/sai khoá API (ví dụ Alchemy cần https://eth-mainnet.g.alchemy.com/v2/<KEY>)
- rpc.ankr.com: URL thiếu/sai khoá API (ví dụ Alchemy cần https://eth-mainnet.g.alchemy.com/v2/<KEY>)