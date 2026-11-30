# Mô phỏng cú sốc USDC trong Curve 3pool

Dự án dùng mô hình tác tử (Agent-Based Model, ABM) để nghiên cứu giá, số dư token và thanh khoản của **DAI, USDC và USDT** trong **Curve 3pool trên Ethereum**. Bài toán chính là quan sát cú sốc USDC lan sang hai đồng còn lại ra sao và xem pool thay đổi thế nào khi giá quay về gần 1 USD.

## Tổng quan mô hình

Mô hình gồm ba nhóm tác tử tương tác qua cơ chế định giá **Curve StableSwap**:

- **Holder** giữ hoặc đổi token theo biến động giá, độ lệch peg và rủi ro nắm giữ.
- **Liquidity Provider (LP)** nạp hoặc rút thanh khoản theo rủi ro và lợi suất phí.
- **Arbitrageur** giao dịch chênh lệch giữa pool và thị trường ngoài khi có lãi sau phí, gas và chi phí thực thi, trong giới hạn vốn khả dụng.

Mỗi lượt chạy **240 giờ**, bắt đầu bằng giá và số dư quan sát tại giờ 0. Áp lực bán USDC và rút thanh khoản tăng qua 6 giờ đầu, hướng giá USDC về **0,97 / 0,92 / 0,85 USD** theo ba mức Nhẹ, Vừa và Cú sốc mạnh. Sau đó, báo giá pool tiếp tục thay đổi theo số dư, giao dịch và giá tham chiếu ngoài. Chỉ số niềm tin của Holder/LP và giới hạn giao dịch ngoài có thể bật hoặc tắt để đối chiếu.

Giao diện Streamlit so sánh **giá, số dư và hoạt động LP** của kịch bản với dữ liệu quan sát cùng giờ. **Arbitrage** được so với lượt mô phỏng không sốc dùng cùng seed và cấu hình, vì dữ liệu gốc chưa phân loại riêng các lệnh arbitrage. Kết quả giúp phân biệt phục hồi giá với phục hồi số dư và thanh khoản.

## Nguồn dữ liệu

Dữ liệu nền được thu thập từ **Ethereum qua RPC**, **DefiLlama**, **CoinGecko** và **Curve API**, gồm trạng thái pool, số dư token, giá thị trường, sự kiện swap/LP và thông tin chi phí gas.

Bộ dữ liệu bao phủ **31/10/2026 08:00 UTC đến 29/11/2026 07:00 UTC**, gồm **696 mốc và 695 khoảng giờ**. Mô hình dùng dữ liệu để khởi tạo pool, lấy giá thị trường và chi phí gas, đồng thời đối chiếu kết quả. Trang dữ liệu nền hiển thị toàn bộ cửa sổ quan sát.

Các mức stress lấy cảm hứng từ sự kiện SVB tháng 3/2023. Mức chiết khấu, liên kết USDC–DAI và quy tắc hành vi tác tử là giả định dùng để khảo sát cơ chế trên bộ dữ liệu năm 2026.

## Cấu trúc dự án và tài liệu

| Thư mục | Nội dung | Tài liệu riêng |
|---|---|---|
| `Stablecoin_ABM_Data_Ready/` | Code thu thập, kiểm tra, chuẩn hóa và dữ liệu đã lưu | [README dữ liệu](Stablecoin_ABM_Data_Ready/README.md) |
| `Stablecoin_ABM_Model/` | Engine ABM, kịch bản, giao diện, đánh giá và kiểm thử | [README mô hình](Stablecoin_ABM_Model/README.md) |

Hướng dẫn cài đặt, cấu hình và lệnh chạy nằm trong README riêng của từng thư mục.
