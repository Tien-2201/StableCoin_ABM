# Stablecoin ABM: dòng vốn và rủi ro trong Curve 3pool

Mô hình Python 3.13 gồm Holder, Liquidity Provider và Arbitrageur có ví/vốn hữu hạn, tương tác trực tiếp qua StableSwap. Giao dịch thay đổi số dư pool, giá, phí và quyết định tiếp theo. Dữ liệu lịch sử khởi tạo pool, hiệu chỉnh hoạt động và cung cấp giá thị trường; các trạng thái pool về sau được mô phỏng nội sinh.

## Cấu trúc và chạy nhanh

Giữ thư mục mô hình ở cạnh thư mục dữ liệu hiện có:

```text
StableCoin/
├── Stablecoin_ABM_Data_Ready/   # giữ nguyên
└── Stablecoin_ABM_Model/
    ├── app.py
    ├── config.toml
    ├── app_pages/             # trang chủ, chạy kịch bản, kết quả, dữ liệu
    ├── abm/
    └── tests/
```

PowerShell, từ `Stablecoin_ABM_Model`:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m streamlit run app.py
```

Mở địa chỉ Streamlit hiển thị, mặc định `http://localhost:8501`. Dùng Streamlit **1.67 trở lên**, tương thích với giao diện đã kiểm thử trong `.venv` hiện tại. Không cần RPC hoặc API key để mô phỏng bằng dữ liệu đã có.

## Chạy kịch bản và đọc kết quả

1. **Trang chủ & thuật ngữ:** giải thích ba nhóm tác tử; tra cứu chỉ số, ký hiệu, đơn vị, tham số và danh mục preset. Có ô tìm kiếm thuật ngữ.
2. **Chạy kịch bản:** chọn preset; các thanh depeg, LP run, migration và arbitrage lập tức nạp đúng giá trị. Bật **Cho phép tùy chỉnh cường độ cú sốc** để chỉnh; **Khôi phục bộ tham số gốc** để đặt lại. Có bảng tham số chính xác chuẩn bị chạy.
3. Chọn **Một kịch bản** hoặc **Nhiều kịch bản**. Chế độ nhiều kịch bản cho phép chọn một nhóm hoặc chọn tất cả; tự thêm baseline một lần. Cùng coin và thời gian sốc, mỗi kịch bản dùng mức sốc riêng của preset. Có thể điều chỉnh thời gian mô phỏng, seed, số lần lặp và hành vi tác tử.
4. Bấm **Chạy mô hình và đánh giá**. Thanh tiến trình hiển thị số lần hoàn thành; sau khi chạy xong tự chuyển sang **Kết quả & đánh giá**. Chỉ đổi lựa chọn không tự chạy lại mô hình.
5. Lọc kịch bản, chọn chỉ số và lần chạy cần xem. Biểu đồ so sánh dùng trung bình theo seed; vùng vàng là plateau cú sốc. Bảng biến động hiển thị trung bình/độ lệch chuẩn/min/max; bảng ghép cặp hiển thị Δ = kịch bản − baseline cùng seed.
6. **Dữ liệu nền:** kiểm tra giá, số dư lịch sử và nguồn gốc dữ liệu; tùy chọn cập nhật giá qua collector gốc.

Các bảng, trục, chú giải và nhật ký có tên tiếng Việt cùng đơn vị. Các tỷ lệ được nhân 100 khi hiển thị (%); CSV gốc giữ tỷ lệ 0–1. LP run một lần khác với tổng LP tự rút sau đó. Áp lực chuyển vốn 0,8 không có nghĩa áp đặt 80% vốn chuyển đi; arbitrage ×3 không bảo đảm volume tăng đúng ba lần.

## Nhận xét tự động sau mỗi lần chạy

`abm/assessment.py` sinh nhận xét bằng quy tắc xác định từ **số liệu thực sự của kết quả**, gồm thanh khoản, dòng vốn, mất cân bằng, lệch giá, LP, arbitrage, phục hồi và so sánh baseline cùng seed. Hoạt động offline; không cần API hay mô hình ngôn ngữ. Mỗi seed có nhận xét riêng.

Thang mô tả theo suy giảm thanh khoản tối đa: dưới 20%; từ 20% đến dưới 50%; từ 50% trở lên. Đây là ngưỡng trình bày, chưa hiệu chỉnh thành xác suất khủng hoảng. Baseline không gán thời gian phục hồi; thiếu chuỗi giờ hậu sốc được ghi **Chưa xác nhận**, không thay bằng 0 giờ. Phục hồi chênh giá không khẳng định thanh khoản đã phục hồi.

Giao diện cho tải CSV, `assessment.md`, metadata JSON hoặc ZIP chứa toàn bộ nhận xét và metadata của thí nghiệm. Kết quả giữ trong phiên Streamlit; tải trước khi kết thúc phiên nếu muốn lưu lâu dài.

Chạy bằng dòng lệnh:

```powershell
.venv\Scripts\python.exe -m abm --scenarios baseline combined --steps 120 --repetitions 3
.venv\Scripts\python.exe -m abm --scenarios baseline depeg_1pct depeg_5pct depeg_10pct lp_run_20pct lp_run_50pct migration arb_weak arb_strong combined
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Kết quả CLI ở `runtime/results/<scenario>_<seed>/`: `hourly.csv`, `transactions.csv`, `metadata.json` và **`assessment.md`**; bảng tổng hợp `comparison.csv`. Chạy lại cùng kịch bản và seed sẽ ghi đè kết quả tương ứng. Để có so sánh trong nhận xét, thêm `baseline` vào danh sách kịch bản. Không coi khoảng min–max giữa các seed là khoảng tin cậy.

## Dữ liệu và cấu hình

`config.toml` là cấu hình mặc định. CLI nhận `--config <file>`. Các đường dẫn tương đối trong cấu hình được tính từ vị trí file cấu hình, kể cả biến môi trường ghi đè:

```powershell
$env:STABLECOIN_DATA_DIR = 'D:\Research\Stablecoin_ABM_Data_Ready'
$env:STABLECOIN_RUNTIME_DIR = 'D:\Research\model-runtime'
```

`.env.example` chỉ là mẫu, không được tự động nạp. Không lưu API key vào code. Không đặt runtime bên trong thư mục dữ liệu.

Mô hình chỉ đọc các cột cần dùng từ `data/abm30/dataset/` và đọc metadata từ `manifest.json`. Cửa sổ cố định lấy từ `model_dataset_window`: **2026-10-31 08:00 UTC đến 2026-11-29 07:00 UTC**, gồm 696 mốc/695 khoảng giờ. Mặc định dùng 72 giờ đầu để hiệu chỉnh, bắt đầu mô phỏng tại mốc 72 và chạy 120 giờ. Điều kiện `start_index + steps < số mốc trạng thái` bảo đảm có mốc cuối cho mỗi khoảng giờ.

Không reset pool theo trạng thái quan sát từng giờ; làm vậy sẽ xóa tác động tích lũy của tác tử. Giá lịch sử được giữ làm thị trường ngoài và cú sốc chỉ là lớp điều chỉnh có thời hạn, sau đó suy giảm theo hàm mũ. Đây là stress counterfactual trên dữ liệu nền, không phải tái hiện chính xác giao dịch lịch sử.

Không sửa, di chuyển hoặc sao chép thư mục dữ liệu. Công thức được nạp trực tiếp từ `abm_data/stableswap.py` tại đường dẫn dữ liệu. Tắt tạo bytecode để tránh sinh `__pycache__` tại nguồn. `runtime/` chỉ được dùng cho cache cập nhật giá và kết quả do mô hình tạo, không được đưa vào ZIP.

## API và cache

Nút **Cập nhật giá qua collector gốc**, hoặc CLI `--refresh-prices`, gọi trực tiếp `Collector.prices()` của dự án dữ liệu. Kế thừa nguyên endpoint, địa chỉ token, request params, giới hạn/chia chunk, ưu tiên DefiLlama/CoinGecko và dung sai ghép mốc của code gốc. Grid lấy đúng cửa sổ metadata, không tự đổi sang ngày hiện tại. Chỉ cập nhật giá cần thiết; không thu thập lại state, logs, LP hoặc dữ liệu không phục vụ mô hình.

Collector chạy trong thư mục tạm thuộc runtime, không ghi vào nguồn. Giá mới hợp lệ được chuẩn hóa UTC và hợp nhất theo `(ts_utc, token)` với cache; API thiếu một phần hoặc lỗi vẫn giữ các hàng hợp lệ đã lưu. Không ghi đè dữ liệu tốt bằng NaN, giá âm hoặc timestamp lỗi. Khi có giá mới hợp lệ, cache hợp nhất được ghi atomically ở `runtime/cache/prices.csv`; nếu toàn bộ API lỗi thì dùng cache hiện có và không tạo bản sao cache mới. Nguồn gốc và trạng thái đi kèm từng hàng. Thiếu giá trong cửa sổ mô phỏng, thiếu gas hoặc thiếu dữ liệu hiệu chỉnh sẽ báo lỗi; không tự thay bằng giá 1 USD hoặc dữ liệu ngẫu nhiên.

Phân loại:

| Nhãn | Ý nghĩa |
|---|---|
| REAL | Giá quan sát mới nhận từ API trong lần cập nhật hiện tại |
| CACHED | Quan sát thật đã lưu; kể cả REAL từ phiên trước khi đọc lại |
| ESTIMATED | Giá trị nguồn có `derived_*`/`assumed_*`, tham số hiệu chỉnh, vốn và sở thích giả định |
| SIMULATED | Giá/số dư/giao dịch/chỉ số do mô hình tạo |
| MISSING | Không có giá trị dùng được; không được ngụy trang thành quan sát |

`origin` giữ chi tiết observed/derived/assumed. `status` mô tả lớp nguồn/truy cập, không biến cache thành bằng chứng xác thực on-chain. Metadata kết quả lưu cửa sổ, trạng thái đầu, tham số, seed, hiệu chỉnh và giả định. Chi phí gas trong bộ dữ liệu có nguồn thống kê `derived_stat`, không phải đo trực tiếp chi phí từng giao dịch mô phỏng.

## Module

`abm/data.py`, `cache.py`, `stable_swap.py`, `agents.py`, `simulation.py`, `metrics.py`, `scenarios.py` là phần mô hình. `assessment.py` sinh đánh giá; `catalog.py` chứa thuật ngữ, tên kịch bản và đơn vị; `ui.py` hỗ trợ giao diện. `app.py` điều hướng tới bốn trang trong `app_pages/`; `.streamlit/config.toml` cấu hình màu sắc và kiểu hiển thị. Xem [MODEL.md](MODEL.md) về công thức, chỉ số và giới hạn; [VALIDATION.md](VALIDATION.md) về kiểm thử thực hiện.

Bộ kiểm thử cần thư mục dữ liệu gốc để chạy kiểm thử tích hợp. Không đóng gói `runtime/`, `.venv/`, `.env` hoặc thư mục dữ liệu khi chia sẻ mã nguồn.
