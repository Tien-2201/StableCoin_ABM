# Stablecoin ABM · ba mức sốc
Mô hình Holder, LP và Arbitrageur mô phỏng giá, số dư và cơ cấu DAI/USDC/USDT trong Curve 3pool. Dữ liệu thật khởi tạo pool và giá tham chiếu/gas; công thức StableSwap giữ nguyên.

## Chạy ứng dụng
Từ thư mục mô hình, trong PowerShell:
```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m streamlit run app.py
```
Nếu chưa có môi trường, tạo bằng `py -3.13 -m venv .venv`. Giữ thư mục dữ liệu Stablecoin_ABM_Data_Ready cùng cấp. Streamlit từ 1.64, mặc định localhost:8501.

Dùng đúng Python trong `.venv` khi chạy ứng dụng và kiểm thử để tránh dùng nhầm bộ thư viện của Python hệ thống.

## Cơ cấu tác tử

Mặc định có **1.200 Holder, 240 LP và 60 Arbitrageur**. Mỗi nhóm chia thành nhỏ, trung và whale. Tổng nguồn lực của mỗi nhóm vẫn lấy theo quy mô pool ban đầu. Các tầng lần lượt nắm **20%, 30% và 50%** tổng nguồn lực của nhóm, gồm số dư ví Holder, cổ phần và ví LP, hoặc vốn USD của Arbitrageur. Số tác tử được cấu hình trong `config.toml`.

Log swap 3pool cho thấy khoảng 5% địa chỉ giao dịch đứng đầu chiếm xấp xỉ 92% lượng token đầu vào. Địa chỉ có thể là hợp đồng gom lệnh và khối lượng giao dịch khác với số dư nắm giữ. Mô hình dùng mức phân bổ 50% cho nhóm whale như một giả định thận trọng, áp dụng cho cả ba vai trò. File `metadata.json` ghi cơ cấu vốn ban đầu và `transactions.csv` ghi tầng của tác tử để đối chiếu kết quả.

## Ba kịch bản duy nhất
| Mức | Mục tiêu USDC giờ 6 (USD) | LP rút theo kịch bản | Chiết khấu ngoài USDC / DAI | Hạn mức ngoài còn | Chờ tiền | Mốc hỗ trợ |
|---|---:|---:|---:|---:|---:|---:|
| Nhẹ | 0,97 | 5% | 3% / 1,05% | 85% | 1 giờ | 8 giờ |
| Vừa | 0,92 | 15% | 8% / 4,8% | 70% | 3 giờ | 24 giờ |
| Cú sốc mạnh | 0,85 | 30% | 15% / 12,75% | 55% | 6 giờ | 42 giờ |

Giờ 0 dùng giá và số dư gốc. Trong 6 giờ đầu, LP rút theo từng bước và mô hình tính lượng bán bổ sung để đưa USDC gần mục tiêu. Nếu giao dịch trong giờ đã đẩy giá xuống thấp hơn mốc đó, giá được giữ theo kết quả giao dịch. Chiết khấu ngoài tăng trong 6 giờ đầu và giảm một nửa mỗi 8 giờ sau mốc hỗ trợ.

## Niềm tin là chỉ số trong mô hình
Niềm tin C là ký ức về chiết khấu của từng coin so với giá lịch sử. C bắt đầu từ 1, cập nhật trước khi tác tử hành động mỗi giờ và tiến về `clip(giá_tham_chiếu/giá_lịch_sử, 0, 1)`. Hệ số cập nhật là `1 − 2^(−1/h)`, với `h = 6 giờ` mặc định cho cả chiều giảm và hồi phục. Đây là giả định cần kiểm tra độ nhạy.

Holder và LP dùng `max(|giá_pool − 1|, 1 − C)` cho phần rủi ro giá. Xác suất giao dịch và quy mô lệnh Holder vẫn dựa trên lệch peg, vốn và thanh khoản. Arbitrage dựa trên lợi nhuận, vốn khả dụng, gas, hạn mức và tiền chờ. Các cột stress về giá, tồn kho, thanh khoản và thị trường ngoài trong `hourly.csv` phục vụ chẩn đoán; công thức C chỉ dùng tỷ lệ giá tham chiếu.

## Sử dụng
1. Chọn Nhẹ/Vừa/Cú sốc mạnh cho USDC và hai cơ chế, bấm **Chạy mô hình**. Đổi lựa chọn không tự chạy.
2. Mỗi mức chạy **240 giờ / 241 mốc thời gian**, mặc định 3 seed cùng tham số. Đường kịch bản trên biểu đồ là trung bình các lượt.
3. Xem hai đường base và kịch bản cho giá và số dư mỗi coin. LP so với số liệu nạp/rút quan sát theo cùng giờ. Arbitrage so với lượt mô phỏng không sốc, ghép theo seed và cấu hình.
4. Tải ZIP gồm kết quả, base quan sát và các lượt base không sốc. Kết quả lưu tự động tại runtime/scenarios/<study_id>/.

Tab **Thanh khoản** hiển thị biến động từ giờ 0 đến giờ 240 theo tỷ lệ giá trị dự trữ so với ban đầu, dùng giá cố định tại giờ 0. Biểu đồ so sánh trung bình kịch bản với base mô phỏng không sốc cùng seed và cấu hình. Hai chỉ số cho biết trung bình mức suy giảm tối đa từng lượt và thay đổi cuối kỳ; có bảng từng giờ và nút tải CSV. Mức 100% là quy mô ban đầu, dưới 100% là giảm, trên 100% là tăng. Chỉ số gồm tác động của swap và LP, chưa đo đầy đủ khả năng thực thi lệnh hoặc mất cân bằng từng coin.

**Bật niềm tin**: áp chỉ số tính toán vào Holder/LP. Tắt thì C=1, chỉ số chẩn đoán vẫn lưu nhưng không tác động hành vi. **Giới hạn thị trường ngoài**: áp cap/impact/chờ tiền; tắt thì venue lý tưởng, vẫn có gas, phí pool và vốn hữu hạn. Hai lựa chọn giữ để đối chiếu, không phải kịch bản riêng.

Trang dữ liệu vẫn giữ đầy đủ **696 mốc / 695 giờ**, biểu đồ giá, reserve, swap/LP và gas. Không nén lịch sử thành 240 giờ; dùng đúng 241 timestamp đầu cho mô phỏng. Không sửa dữ liệu nguồn, không ép giá trở về peg.

## Phục hồi và giới hạn
Phục hồi: từng mất peg và giữ trong vùng 1 USD ±0,2% ít nhất 6 giờ liên tục đến cuối kỳ. Trung bình chỉ dùng lượt thành công; thất bại để trống, không gán 0. Nhận xét ngắn nêu giá, phục hồi và thay đổi số dư từng coin so trước sốc.

Báo giá pool là giá biên quy đổi qua thị trường ngoài. Khi pool mất cân bằng mạnh, báo giá có thể chênh đáng kể so với giá thị trường hoặc giá thực thi của một lệnh lớn. Thay đổi số dư gồm cả swap và hoạt động LP. Cơ chế quy đổi của tổ chức phát hành và PSM của DAI nằm ngoài phạm vi mô hình.

## CLI và kiểm thử
```powershell
.venv\Scripts\python.exe -X utf8 -m abm --scenarios mild moderate severe --repetitions 3
.venv\Scripts\python.exe -X utf8 -m abm --scenarios severe --no-confidence --no-external-market
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```
CLI mặc định moderate, --steps chỉ nhận 240. Cùng engine Study/run với UI. Manifest có tham số, cờ, seed và fingerprint code/dữ liệu. Protocol hiện tại là trust_memory240_v6.

Nhãn dữ liệu gồm REAL (quan sát mới), CACHED (quan sát đã lưu), ESTIMATED (giả định) và SIMULATED (kết quả mô hình). Cache/API dùng collector gốc và giữ cache hợp lệ khi cập nhật lỗi.
