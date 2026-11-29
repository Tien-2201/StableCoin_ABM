# Kiểm chứng bàn giao

Đã kiểm thử bản cập nhật trong workspace bằng Python 3.13.7 và Streamlit 1.67.0 trên Windows, dùng `.venv` của dự án.

## Kết quả thực hiện

- **35/35 kiểm thử qua**, gồm 24 kiểm thử mô hình/cache, 6 kiểm thử đánh giá và biểu đồ, 5 kiểm thử tương tác giao diện.
- AppTest xác nhận: mọi preset tự nạp đúng tham số; khôi phục sau tùy chỉnh; baseline không chạy trùng; chọn tất cả 10 kịch bản; lọc từng kịch bản vẫn có biểu đồ/nhận xét; đổi trang giữ tham số và kết quả; tra cứu thuật ngữ và trang dữ liệu chạy được.
- Kiểm tra ứng dụng đang chạy qua agent API của Streamlit trên localhost: vào trang chủ → chọn kịch bản kết hợp → xác nhận tham số 5% / 40% / 0,6 / ×0,25 → chạy 120 giờ → tự chuyển sang kết quả. Xác nhận 9 biểu đồ, bảng đối chiếu, nhận xét có số liệu và thao tác đổi chỉ số sang suy giảm thanh khoản (%). Trang dữ liệu cũng trả trạng thái ready, không có exception.
- Theo dõi console server trong các thao tác trên: không có cảnh báo hoặc traceback mới. Kiểm tra qua agent API xác minh logic và dữ liệu biểu đồ; chưa đánh giá hiển thị bằng trình duyệt ở mọi kích thước màn hình.
- Chạy lại CLI **10 kịch bản × 3 seed (42, 43, 44) × 120 giờ**, tổng 30 lần chạy. Mọi lần hoàn thành, xuất CSV/JSON và **30 file `assessment.md`**; không có lỗi kế toán. Nhận xét stress so sánh đúng baseline cùng seed.
- Sai số bảo toàn lớn nhất trong 30 lần chạy: **7.38 × 10⁻⁷ token**, so với quy mô pool đầu khoảng 161 triệu token.
- LP run 20% và 50% cho suy giảm thanh khoản xấp xỉ 20% và 50% trong cấu hình mặc định, phù hợp cơ chế rút theo tỷ lệ.
- Một kiểm thử riêng xác nhận arbitrage có thể bổ sung coin gần cạn, không bị giới hạn sai theo reserve coin đầu vào; lợi nhuận phải dương sau gas.
- `git diff` của thư mục `Stablecoin_ABM_Data_Ready` không có thay đổi sau triển khai/kiểm thử.

Kết quả stress phụ thuộc mạnh giả định: với ngưỡng LP mặc định, depeg 1% có thể gây suy giảm thanh khoản khoảng 90–92%; kịch bản kết hợp khoảng 97.8–97.9%. Đây là hệ quả của quy tắc rút LP và vốn giả định, **không phải ước lượng thực nghiệm xác suất hoặc tổn thất của Curve**. Cần khảo sát độ nhạy ngưỡng LP, tốc độ rút, vốn arbitrage và hiệu chỉnh thêm trước khi sử dụng trong kết luận nghiên cứu.

## Phạm vi chưa kiểm chứng

`.venv` hiện có `pycryptodome`. Bản cập nhật này tập trung kịch bản, đánh giá và UI; không gọi API bên ngoài. Đã kiểm thử nhánh API lỗi, hợp nhất API/cache một phần, ưu tiên hàng mới hợp lệ, giữ cache khi hàng mới lỗi, chuẩn hóa UTC, loại trùng và ghi atomically.

Môi trường chưa có ty/mypy; chưa thực hiện kiểm tra kiểu tĩnh bằng hai công cụ này. Các kiểm thử chạy được bằng interpreter thật của dự án.

AppTest trên Python 3.13/Windows cần chạy ngoài sandbox ở môi trường này vì ACL của thư mục tạm. Mã runtime của mô hình dùng thư mục tạm có ACL kế thừa trong runtime và kiểm tra đường dẫn trước khi dọn dẹp. Kiểm thử UI không thay thế đánh giá hiển thị bằng trình duyệt ở mọi kích thước màn hình.

Các kiểm thử bao gồm invariant và phí StableSwap, round trip, mint/burn LP, ví hữu hạn, phản ứng Holder/LP, arbitrage sau gas, cache và timestamp UTC, hiệu chỉnh không dùng tương lai, tính tái lập seed, bảo toàn token/shares, mọi loại kịch bản và tương tác giao diện Streamlit.

Kiểm thử công thức dùng thêm bảng đối chiếu get_dy on-chain sẵn có của nguồn; đó là bằng chứng thu thập trước, không phải đối chiếu blockchain mới trong lần bàn giao này. Kiểm thử tổng thể là xác minh triển khai và cơ chế, chưa phải xác thực kinh tế ngoài mẫu.
