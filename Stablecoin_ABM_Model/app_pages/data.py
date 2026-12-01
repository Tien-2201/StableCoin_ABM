import streamlit as st
import pandas as pd
from abm import TOKENS
from abm.plots import line
from abm.data import refresh_prices
from abm.ui import context, cached_data, dataframe, altair_chart

st.title("Dữ liệu nền và nguồn gốc", icon=":material/database:")
base, data = context()
st.caption(f"Cửa sổ UTC: {data.window['start_utc']} → {data.window['end_utc']}. Giữ nguyên thư mục nguồn.")
states = data.states.sort_values("ts_utc")
hours = int((states.ts_utc.iloc[-1] - states.ts_utc.iloc[0]).total_seconds() / 3600)
st.subheader(f"Dữ liệu lịch sử · {hours} giờ / {len(states)} mốc")
lo, hi = st.slider("Khoảng giờ dữ liệu gốc", 0, hours, (0, hours), key="history_range")
start = pd.Timestamp(states.ts_utc.iloc[0]) + pd.to_timedelta(int(lo), unit="h")
end = pd.Timestamp(states.ts_utc.iloc[0]) + pd.to_timedelta(int(hi), unit="h")
observed = states.loc[states.ts_utc.between(start, end)]
prices = data.prices.loc[data.prices.ts_utc.between(start, end)]
price_plot = prices.rename(columns={"ts_utc": "UTC", "token": "Coin", "price_usd": "Giá (USD)"})
altair_chart(line(price_plot, "UTC", "Giá (USD)", "Coin", peg=True),
                key="history_prices", alt="Giá lịch sử DAI USDC USDT trên toàn cửa sổ dữ liệu, tham chiếu 1 USD")
st.caption("Giá ngoài thị trường đã tải về; đây là dữ liệu lịch sử, không phải kết quả mô phỏng. Kéo biểu đồ để phóng to.")
balances = observed[["ts_utc", *[f"bal_{t}" for t in TOKENS]]].rename(columns={"ts_utc": "UTC", **{f"bal_{t}": t for t in TOKENS}})
altair_chart(line(balances.melt("UTC", var_name="Coin", value_name="Số dư (token)"), "UTC", "Số dư (token)", "Coin"),
                key="history_balances", alt="Số dư thực tế của ba coin trong 3pool")
# Source flow rows describe intervals, unlike endpoint state/price rows.
flows = data.flows.loc[(data.flows.ts_utc >= start) & (data.flows.ts_utc < end)].copy()
market = data.market(pd.DatetimeIndex(flows.ts_utc))
for kind, prefix in (("LP gửi (USD)", "lp_add_amount_"), ("LP rút (USD)", "lp_remove_amount_")):
    flows[kind] = sum(flows[f"{prefix}{coin}"].to_numpy() * market[coin].to_numpy() for coin in TOKENS)
flows["Swap đầu vào (USD)"] = sum(flows[f"vol_sold_{a}_to_{b}"].to_numpy() * market[a].to_numpy()
                                for a in TOKENS for b in TOKENS if a != b)
flow_plot = flows.rename(columns={"ts_utc": "UTC"}).melt("UTC", value_vars=["LP gửi (USD)", "LP rút (USD)", "Swap đầu vào (USD)"], var_name="Hoạt động", value_name="USD/giờ")
altair_chart(line(flow_plot, "UTC", "USD/giờ", "Hoạt động", zero=True), key="history_flows",
                alt="Giá trị LP gửi rút và swap lịch sử theo giờ, định giá theo giá cùng giờ")
st.caption(f"{len(observed)} mốc trạng thái và {len(flows)} khoảng dòng giao dịch trong khoảng đang chọn. Không cộng cả đầu vào và đầu ra của một swap.")
gas = data.gas.loc[data.gas.ts_utc.between(start, end)].rename(columns={"ts_utc": "UTC", "swap_fee_usd_3pool": "USD/lệnh"}).assign(Loại="Ước lượng gas swap")
altair_chart(line(gas, "UTC", "USD/lệnh", "Loại"), key="history_gas", alt="Chi phí gas swap ước lượng từ nguồn dữ liệu lịch sử")
st.subheader("Bảng 1 · Kiểm tra tính đầy đủ")
audit = data.audit.copy()
audit["table"] = audit.table.replace({"states": "Trạng thái 3pool", "prices": "Giá token", "flows": "Dòng giao dịch", "gas": "Chi phí gas"})
dataframe(audit.rename(columns={"table": "Bảng nguồn", "input_rows": "Số dòng đầu vào", "valid_rows": "Dòng hợp lệ",
                                      "rejected_or_outside_window": "Dòng loại / ngoài cửa sổ", "missing_cells": "Ô thiếu"}),
             hide_index=True, alt="Kiểm tra số dòng hợp lệ và ô thiếu")
st.subheader("Bảng 2 · Nguồn gốc giá theo coin")
counts = data.prices.groupby(["token", "origin", "status"]).size().rename("Số mốc giá").reset_index()
dataframe(counts.rename(columns={"token": "Stablecoin", "origin": "Nguồn gốc chi tiết", "status": "Trạng thái"}),
             hide_index=True, alt="Nguồn và số mốc giá từng stablecoin")
st.caption("CACHED = quan sát đã lưu; REAL = quan sát mới từ API; ESTIMATED = suy ra/ước lượng; SIMULATED = kết quả mô hình.")
if st.button("Cập nhật giá qua collector gốc", key="refresh_prices", icon=":material/refresh:"):
    with st.spinner("Đang cập nhật giá; khi API lỗi sẽ giữ cache hợp lệ…"):
        notes = refresh_prices(base, data)
    cached_data.clear()
    st.session_state.refresh_notes = notes
    st.rerun()
for note in st.session_state.get("refresh_notes", []):
    st.info(note)
