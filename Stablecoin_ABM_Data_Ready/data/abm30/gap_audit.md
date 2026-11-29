# Kiểm tra dữ liệu còn thiếu (30 ngày, lưới giờ UTC)

- Endpoint chọn: main=`ethereum-rpc.publicnode.com`, logs=`eth.drpc.org`, archive state=`eth.drpc.org`

## Trạng thái từng bước thu thập

| Bước | Trạng thái | Chi tiết |
|---|---|---|
| pools_and_anchor | ok |  |
| block_map | ok |  |
| prices | ok |  |
| gas | ok |  |
| state | ok |  |
| events | ok |  |
| liquidity_api | ok |  |
| transfers | skipped | không cần (đã có state archive) |
| select_endpoints | ok |  |
| swap_gas_sample | ok |  |

## Độ phủ (chế độ nghiêm: chưa nội suy/giả định)

| dataset               | series   |   hours |   observed |   derived_by_formula_or_accounting |   missing | plan_or_cause                                                                                               |
|:----------------------|:---------|--------:|-----------:|-----------------------------------:|----------:|:------------------------------------------------------------------------------------------------------------|
| pool_state_3pool      | nan      |     696 |        696 |                                  0 |         0 | thiếu → cần archive state HOẶC Transfer logs 30 ngày (dựng lại từ số dư neo); không có thì để trống         |
| pool_state_usdc_usdt  | nan      |     696 |        696 |                                  0 |         0 | thiếu → cần archive state HOẶC Transfer logs 30 ngày (dựng lại từ số dư neo); không có thì để trống         |
| prices                | DAI      |     696 |        696 |                                  0 |         0 | thiếu → giá chéo qua giá biên pool (nếu có reserves) → nội suy ≤6h (derived_interp); còn lại để trống       |
| prices                | ETH      |     696 |        696 |                                  0 |         0 | thiếu → giá chéo qua giá biên pool (nếu có reserves) → nội suy ≤6h (derived_interp); còn lại để trống       |
| prices                | USDC     |     696 |        696 |                                  0 |         0 | thiếu → giá chéo qua giá biên pool (nếu có reserves) → nội suy ≤6h (derived_interp); còn lại để trống       |
| prices                | USDT     |     696 |        696 |                                  0 |         0 | thiếu → giá chéo qua giá biên pool (nếu có reserves) → nội suy ≤6h (derived_interp); còn lại để trống       |
| flows_swaps_3pool     | nan      |     695 |        695 |                                  0 |         0 | swap: log RPC hoặc Curve Prices API (observed_api); LP: chỉ log RPC. KHÔNG thể suy ra bằng công thức        |
| flows_lp_3pool        | nan      |     695 |        695 |                                  0 |         0 | swap: log RPC hoặc Curve Prices API (observed_api); LP: chỉ log RPC. KHÔNG thể suy ra bằng công thức        |
| flows_swaps_usdc_usdt | nan      |     695 |        695 |                                  0 |         0 | swap: log RPC hoặc Curve Prices API (observed_api); LP: chỉ log RPC. KHÔNG thể suy ra bằng công thức        |
| flows_lp_usdc_usdt    | nan      |     695 |        695 |                                  0 |         0 | swap: log RPC hoặc Curve Prices API (observed_api); LP: chỉ log RPC. KHÔNG thể suy ra bằng công thức        |
| gas                   | base_fee |     696 |        696 |                                  0 |         0 | base fee từ header block; priority fee cần eth_feeHistory lịch sử; thiếu → phí tính theo base fee và gắn cờ |

## Năng lực endpoint

| host | chain | fresh | header 30d | logs 30d | span | state 30d |
|---|---|---|---|---|---|---|
| ethereum-rpc.publicnode.com | True | True | True | False | 0 | False |
| eth.llamarpc.com | False | False | False | False | 0 | False |
| rpc.ankr.com | False | False | False | False | 0 | False |
| eth.drpc.org | True | True | True | True | 100 | True |
| 1rpc.io | True | True | True | True | 50 | True |
| cloudflare-eth.com | True | False | False | False | 0 | False |

## Ghi chú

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