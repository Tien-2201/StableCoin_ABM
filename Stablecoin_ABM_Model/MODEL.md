# Cơ chế, công thức và giới hạn

## Pool và StableSwap

Thứ tự token cố định DAI, USDC, USDT. Số dư dùng token đã chia decimals (DAI 18; USDC/USDT 6 theo dữ liệu nguồn). Không nhân giá thị trường vào số dư dùng trong invariant; mất peg làm thay đổi động cơ giao dịch, không thay đổi cơ học rate của hợp đồng 3pool.

Tái sử dụng công thức Newton của nguồn, `n=3`, `Ann=A*n` với `A` là giá trị `A()` đã chuẩn hóa theo code gốc:

```text
Ann * sum(x) + D = Ann * D + D^(n+1) / (n^n * product(x))
y = get_y(i, j, x_i + dx, balances, A)
dy_gross = x_j - y
dy = dy_gross * (1 - fee)
x_i += dx; x_j -= dy
```

Phí đầu ra giữ trong pool nên D thường tăng sau swap. Giá biên là thương số quote không phí với lệnh nhỏ; trượt giá gồm phí là `10000 * (1 - (dy/dx)/mid)`. Giới hạn số dư và ví kiểm tra trước/sau giao dịch. `A` và fee cố định tại quan sát đầu; không giả định lịch sử A tương lai là thông tin tác tử biết trước.

## Tác tử

Holder có ví ba token hữu hạn. Tổng tài sản Holder ban đầu mặc định bằng 20% tổng token pool, phân bổ đều ba coin và cho các tác tử; đây là endowment giả định, không phải ví on-chain được nhận dạng. Sở thích khác nhau nhờ hệ số ngại rủi ro nhân Uniform(0.5,1.5).

```text
risk_i = abs(p_i - 1) + 0.02 * max(pool_share_i - 1/3, 0)
utility_i = log(p_i / previous_p_i) - risk_aversion * risk_i
utility_shocked_token -= migration_pressure (trong thời gian sốc)
```

Holder chọn coin utility cao nhất (cộng nhiễu nhỏ), bán coin utility thấp nhất đang sở hữu. Xác suất hoạt động bằng mức hoạt động hiệu chỉnh cộng phản ứng lệch peg/chuyển vốn, chặn tại 1. Cỡ lệnh là trung bình volume/count tiền kỳ nhân lognormal, phản ứng cường độ sốc, chặn bởi 20% ví coin bán và 1% reserve coin bán. Giao dịch thực hiện qua pool, tác động tới utility và giá cho các tác tử sau.

LP ban đầu sở hữu toàn bộ LP shares của pool; mỗi LP có thêm ví token bằng phần tương ứng của 5% số dư đầu. Dùng shares nội bộ khởi tạo bằng D thay vì khẳng định đó là tổng cung 3Crv on-chain. Phân chia quyền sở hữu, mint và burn nhất quán:

```text
withdraw_amounts = balances * burn_shares / total_shares
deposit_amounts = balances * ratio
minted_shares = total_shares * ratio
```

LP gửi/rút theo tỷ lệ để tránh viết lại cơ chế phí deposit mất cân bằng. Rủi ro bằng max lệch peg cộng 0.05 lần mức tăng imbalance so với ban đầu. Nếu rủi ro vượt ngưỡng cá nhân cộng lợi suất phí gần nhất, LP có thể rút `lp_withdraw_speed` phần cổ phần của mình. Nếu lợi suất phí kỳ vọng (50% tiền kỳ, 50% giờ trước) lớn hơn mức yêu cầu cộng bù rủi ro, LP có thể gửi thêm từ ví còn lại. Sốc LP rút đồng loạt áp dụng một lần tại giờ sốc, theo đúng tỷ lệ cổ phần hiện có. Không đốt token hay xóa tài sản: token chuyển sang ví LP.

Arbitrageur có vốn USD mặc định tổng bằng 2% TVL ban đầu. Với mọi cặp i→j, chọn lệnh có lợi nhuận cao nhất trên lưới logarit 24 cỡ lệnh, giới hạn vốn và một tỷ lệ tổng giá trị pool. Không chặn theo reserve coin đầu vào: arbitrage cần có thể bổ sung coin đang gần cạn. Chỉ thực hiện nếu:

```text
profit = dy * external_price_j - dx * external_price_i - gas > 0
gas = swap_fee_usd_3pool * arb_gas_multiplier
```

Giả định mua i bên ngoài → swap pool → bán j bên ngoài, hoàn vốn sau vòng giao dịch. Tiền mặt cộng lợi nhuận ròng. Venue bên ngoài có độ sâu vô hạn; token vào/ra venue được ghi trong external ledger. Cường độ arbitrage điều chỉnh trần giao dịch theo reserve; multiplier=0 ngừng hoạt động trong giai đoạn sốc. Không dùng tên agent để suy đoán ví thật nào là arbitrageur.

## Hiệu chỉnh và thứ tự mỗi giờ

Chỉ dùng tối đa 72 giờ flow `observed*` trước `start_index`: xác suất Holder từ số swap/giờ chia số Holder, cỡ lệnh từ tổng volume bán/tổng số swap, lợi suất phí tiền kỳ từ volume × fee/TVL đầu. Không dùng dữ liệu tương lai để hiệu chỉnh. Đây là hiệu chỉnh hoạt động đơn giản; chưa ước lượng utility, ngân sách hay ngưỡng LP bằng tối ưu hóa thống kê.

Mỗi giờ: lấy giá nền và áp cú sốc → rút LP đồng loạt nếu đến giờ → Holder theo thứ tự ngẫu nhiên → LP theo thứ tự ngẫu nhiên → Arbitrageur theo thứ tự ngẫu nhiên → kiểm tra token và shares → đo chỉ số. Tác tử sau luôn nhìn trạng thái pool đã cập nhật. Thứ tự nhóm cố định là giả định có thể ảnh hưởng kết quả. Cùng seed cho baseline/stress; sau khi hành vi tách nhánh, không bảo đảm mọi tác tử dùng cùng chuỗi số ngẫu nhiên ở mọi thời điểm.

Cú sốc giá: `p_stress = p_history * (1 - severity)`. Severity giữ cố định trong duration giờ rồi giảm theo `exp(-elapsed/decay_hours)`. Áp lực chuyển vốn và thay đổi arbitrage chỉ hoạt động trong duration. Không thay toàn bộ lịch sử bằng chuỗi giá tự tạo.

## Chỉ số

| Cột | Định nghĩa |
|---|---|
| `flow_<token>` | Số dư cuối giờ trừ số dư đầu giờ, token; dương là vào pool |
| `net_capital_flow_usd` | Tổng delta token × giá ngoài tại giờ đó; gồm swap và LP, không gồm tái định giá |
| `cumulative_net_flow_usd` | Cộng dồn net flow; khác delta TVL khi thị trường thay đổi |
| `pool_tvl_usd` | Tổng reserve × giá ngoài sau sốc |
| `pool_imbalance` | 0.5 × tổng abs(token share − 1/3); không định giá USD |
| `liquidity_depletion` | 1 − reserve hiện tại định giá theo giá đầu / TVL đầu; âm khi pool tăng; tách ảnh hưởng mark-to-market |
| `pool_price_<token>` | Tỷ giá biên coin→DAI × giá DAI bên ngoài; DAI neo theo giá ngoài |
| `price_deviation` | Max abs(giá pool USD − 1); phụ thuộc neo DAI |
| `relative_mispricing` | Max abs(giá pool / giá ngoài − 1) |
| `mean_slippage_bps` | Trung bình không trọng số chi phí so mid của swap đã khớp; 0 nếu không giao dịch |
| `lp_withdrawal_usd` | Tổng giá trị rút LP trong giờ, không trừ gửi thêm |
| `lp_withdrawal_rate` | Shares đã burn cộng dồn / shares ban đầu; gross turnover, có thể >1 nếu gửi lại rồi rút tiếp |
| `arbitrage_volume_usd` | Tổng dx × giá coin bán, tính một chân pool |
| `arbitrage_profit_usd` | P&L vòng arbitrage sau phí pool và gas giả định |
| `recovery_hours` | Số giờ từ cuối plateau cú sốc đến bắt đầu chuỗi `recovery_hours` giờ liên tiếp có mispricing ≤ tolerance |
| `recovery_censored` | Chưa xác nhận phục hồi trong cửa sổ; không hiểu là chắc chắn không bao giờ phục hồi |

Phục hồi chênh giá không đồng nghĩa phục hồi thanh khoản. Depeg có suy giảm kéo dài sau plateau nên thời gian phục hồi phản ánh cả tail của cú sốc. Baseline không có mốc phục hồi, trả None và không đánh dấu censored.

## Kế toán và phạm vi diễn giải

Sau mỗi giờ: `pool_tokens + holder_wallets + lp_wallets + external_net_tokens` phải bằng tổng ban đầu theo từng coin, trong dung sai số thực. Tổng shares các LP phải bằng supply pool; ví không được âm. External net tokens có thể âm: đây là tài khoản biên của venue ngoài, không phải ví tác tử bị thấu chi. P&L USD arbitrage có sổ riêng và gas trả ra ngoài hệ thống token.

Một pool ba coin cho phép nghiên cứu lan truyền qua inventory: bán coin mất peg làm tăng tồn kho coin đó, giảm reserve coin khỏe; LP rút làm pool mỏng, swap tiếp theo gây biến động lớn hơn. Đây là lan truyền trong 3pool, chưa phải mạng nhiều pool hoặc hệ thống tín dụng. Không mô hình hóa issuer/redemption, collateral DAI, MEV, gas congestion nội sinh, external market impact, thanh lý, admin fee, deposit một coin, tổn thất so HODL hay rủi ro hợp đồng. Không dùng kết quả làm dự báo lợi nhuận hoặc xác suất khủng hoảng thực tế.
