# Stablecoin ABM – Data Collector

Gói này dùng để gọi dữ liệu thật cho mô hình ABM, xử lý/bù các trường dữ liệu thiếu và lưu cache để có thể chạy lại.

## Cài đặt

Mở Terminal tại thư mục chứa file này:

```bash
python -3.13 -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Cài thư viện:

```bash
python -m pip install -r requirements.txt
```

## Cấu hình RPC

Đặt biến môi trường `ETH_RPC_URLS` bằng một hoặc nhiều Ethereum Mainnet RPC, phân tách bằng dấu phẩy. Nên dùng RPC hỗ trợ truy vấn lịch sử/archive để lấy dữ liệu on-chain.

Windows PowerShell:

```powershell
$env:ETH_RPC_URLS="https://YOUR_ARCHIVE_RPC_URL,https://ethereum-rpc.publicnode.com"
```

Không chia sẻ RPC URL có chứa API key.

## Gọi lại dữ liệu

Chạy đúng khoảng thời gian của bộ dữ liệu hiện có:

```bash
python -m abm_data collect --start 2026-10-31T08:00:00Z --end 2026-11-29T07:00:00Z
python -m abm_data audit --start 2026-10-31T08:00:00Z --end 2026-11-29T07:00:00Z
python -m abm_data derive --start 2026-10-31T08:00:00Z --end 2026-11-29T07:00:00Z
```

Thay `--start` và `--end` nếu muốn thu thập một thời điểm khác. Các lần chạy tiếp tục sử dụng cache trong `data/abm30/` khi có thể.

## Dữ liệu có sẵn

- `data/abm30/dataset/`: dataset đã chuẩn hóa, sẵn sàng dùng để xây dựng mô hình.
- `data/abm30/raw_logs/`, `data/abm30/raw_api/` và các file `*_observed*.csv`: cache và dữ liệu quan sát phục vụ kiểm tra hoặc thu thập bổ sung.
- `abm_data/`: code thu thập, kiểm tra, tính toán và xuất dataset.

Bộ dữ liệu hiện tại có **695 khoảng thời gian theo giờ** trong cửa sổ yêu cầu. Một số bảng trạng thái/giá/gas có **696 mốc** vì lưu cả mốc đầu và mốc biên cuối để tính toán các khoảng giờ. Không xóa thư mục `data/abm30/` nếu muốn tận dụng cache khi chạy lại.
