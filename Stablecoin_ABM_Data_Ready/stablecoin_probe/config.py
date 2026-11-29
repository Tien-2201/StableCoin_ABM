"""Cấu hình tập trung. Mọi địa chỉ ở đây là *giả thuyết cần được kiểm chứng on-chain* bởi bộ test
(description() của Chainlink, coins(i)/symbol()/decimals() của pool), không được tin mù quáng."""
import os


def _csv(name, default):
    v = os.getenv(name, "").strip()
    return [x.strip() for x in v.split(",") if x.strip()] if v else default


# Có thể thêm endpoint có key (Alchemy/Infura/QuickNode...) qua biến môi trường ETH_RPC_URLS (phân tách bằng dấu phẩy).
# Key sẽ KHÔNG được ghi vào raw/report (chỉ lưu host).
ETH_RPC_URLS = _csv("ETH_RPC_URLS", [
    "https://ethereum-rpc.publicnode.com",
    "https://eth.llamarpc.com",
    "https://rpc.ankr.com/eth",
    "https://eth.drpc.org",
    "https://1rpc.io/eth",
    "https://cloudflare-eth.com",
])

BLOCKS_PER_DAY = 7200          # ~12s/block sau The Merge
ARCHIVE_DEPTH_DAYS = [1, 7, 30, 90]
LP_FALLBACK_DAYS = [7, 30]     # nếu cửa sổ ngắn không có LP event thì mở rộng dần (ghi rõ trong report)
MAX_BLOCKS_FOR_TIMESTAMP = 500  # số block tối đa tra timestamp trong 1 lần test (phần còn lại ghi là sampling)

TOKENS = {
    "USDC": dict(address="0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", decimals=6, coingecko_id="usd-coin",
                 chainlink="0x8fffffd4afb6115b954bd326cbe7b4ba576818f6", chainlink_desc="USDC/USD"),
    "USDT": dict(address="0xdac17f958d2ee523a2206206994597c13d831ec7", decimals=6, coingecko_id="tether",
                 chainlink="0x3e7d1eab13ad0104d2750b8863b489d65364e32d", chainlink_desc="USDT/USD"),
    "DAI": dict(address="0x6b175474e89094c44da98b954eedeac495271d0f", decimals=18, coingecko_id="dai",
                chainlink="0xaed0c38402a5d19df6e4c03f4e2dced6e29c1ee9", chainlink_desc="DAI/USD"),
}
ETH_USD_FEED = "0x5f4ec3df9cbd43714fe2740f5e3616155c5b8419"

# 3pool + LP token (3Crv) là giả thuyết cần xác minh. Pool USDC/USDT KHÔNG hard-code: được khám phá qua Curve API
# rồi xác minh on-chain. Có thể ép bằng biến môi trường CURVE_USDC_USDT_POOL=0x...
POOLS = {
    "3pool": dict(address="0xbebc44782c7db0a1a60cb6fe97d0b483032ff1c",
                  lp="0x6c3f90f043a72fa612cbac8115ee7e52bde6e490",
                  expect=["DAI", "USDC", "USDT"], source="config"),
}
USDC_USDT_OVERRIDE = os.getenv("CURVE_USDC_USDT_POOL", "").strip().lower() or None

CURVE_POOLS_API_CANDIDATES = [
    "https://api.curve.finance/v1/getPools/all/ethereum",
    "https://api.curve.fi/api/getPools/all/ethereum",
]
DEFILLAMA_COINS = "https://coins.llama.fi"
COINGECKO_BASE = os.getenv("COINGECKO_BASE", "https://api.coingecko.com/api/v3")
COINGECKO_DEMO_KEY = os.getenv("COINGECKO_API_KEY", "")
COINGECKO_PRO_KEY = os.getenv("COINGECKO_PRO_API_KEY", "")
COINGECKO_DELAY_S = float(os.getenv("COINGECKO_DELAY_S", "15"))

PEG_RANGE = (0.90, 1.10)       # giá hợp lệ của stablecoin (sai lệch >10% bị coi là dữ liệu bất thường)
CHAINLINK_MAX_AGE_S = 25 * 3600  # heartbeat 24h

# Gate: nhóm → các tag năng lực bắt buộc (do các check phát ra khi PASS)
REQUIRED_TAGS = {
    "Giá & peg": ["peg:USDC", "peg:USDT", "peg:DAI"],
    "Thông tin pool": ["pool_info:3pool", "pool_info:usdc_usdt"],
    "Reserves/thanh khoản": ["reserves:3pool", "reserves:usdc_usdt"],
    "Lịch sử swap": ["swaps:3pool", "swaps:usdc_usdt"],
    "LP events": ["lp:3pool", "lp:usdc_usdt"],
    "Gas/phí giao dịch": ["gas:eth_mainnet", "eth_usd"],
}
