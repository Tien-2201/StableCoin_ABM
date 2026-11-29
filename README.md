# Mô phỏng dòng vốn và rủi ro trong hệ sinh thái stablecoin

Dự án xây dựng mô hình dựa trên tác tử (Agent-Based Model — ABM) để nghiên cứu sự dịch chuyển dòng vốn và lan truyền rủi ro giữa **DAI, USDC và USDT** thông qua **Curve 3pool trên Ethereum**.

## Tổng quan mô hình

Mô hình gồm ba nhóm tác tử tương tác qua cơ chế định giá **Curve StableSwap**:

- **Holder:** nắm giữ hoặc chuyển đổi stablecoin theo giá, độ lệch peg và mức ngại rủi ro.
- **Liquidity Provider (LP):** cung cấp hoặc rút thanh khoản theo lợi suất phí, rủi ro và trạng thái pool.
- **Arbitrageur:** giao dịch chênh lệch giá giữa pool và thị trường bên ngoài khi có lợi nhuận sau phí và gas.

Các giao dịch làm thay đổi số dư, thanh khoản và giá trong pool. Dự án cho phép so sánh kịch bản cơ sở với các cú sốc mất peg, chuyển vốn, rút thanh khoản và thay đổi hoạt động arbitrage. Giao diện Streamlit hiển thị biểu đồ, chỉ số và đánh giá tự động theo kết quả từng lần chạy.

## Nguồn dữ liệu

Dữ liệu nền được thu thập từ **Ethereum qua RPC**, **DefiLlama**, **CoinGecko** và **Curve API**, gồm trạng thái pool, số dư token, giá thị trường, sự kiện swap/LP và thông tin chi phí gas.

Bộ dữ liệu hiện có sử dụng cửa sổ **31/10/2026 08:00 UTC đến 29/11/2026 07:00 UTC**, tương ứng **695 khoảng giờ và 696 mốc thời gian**. Dữ liệu lịch sử dùng để khởi tạo pool, hiệu chỉnh hoạt động tác tử và cung cấp giá thị trường bên ngoài; diễn biến pool sau khởi tạo do mô hình mô phỏng.

Các giá trị quan sát, dữ liệu cache, giá trị ước lượng và kết quả mô phỏng được phân biệt bằng nhãn nguồn gốc. Kết quả phục vụ phân tích cơ chế và độ nhạy theo giả định, chưa phải dự báo thị trường đã được kiểm định.

## Cấu trúc dự án và tài liệu

| Thư mục | Nội dung | Tài liệu riêng |
|---|---|---|
| `Stablecoin_ABM_Data_Ready/` | Code thu thập, kiểm tra, chuẩn hóa và dữ liệu đã lưu | [README dữ liệu](Stablecoin_ABM_Data_Ready/README.md) |
| `Stablecoin_ABM_Model/` | Engine ABM, kịch bản, giao diện, đánh giá và kiểm thử | [README mô hình](Stablecoin_ABM_Model/README.md) |

Hướng dẫn cài đặt, cấu hình và các lệnh chạy nằm trong README riêng của từng thư mục. Chi tiết công thức và giới hạn mô hình được trình bày trong [MODEL.md](Stablecoin_ABM_Model/MODEL.md).
