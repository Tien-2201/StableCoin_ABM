import streamlit as st
from abm.data import refresh_prices
from abm.ui import context, cached_data

st.title("Dữ liệu nền và nguồn gốc", icon=":material/database:")
base, data = context()
st.caption(f"Cửa sổ UTC: {data.window['start_utc']} → {data.window['end_utc']}. Giữ nguyên thư mục nguồn.")
st.subheader("Bảng 1 · Kiểm tra tính đầy đủ")
audit = data.audit.copy()
audit["table"] = audit.table.replace({"states": "Trạng thái 3pool", "prices": "Giá token", "flows": "Dòng giao dịch", "gas": "Chi phí gas"})
st.dataframe(audit.rename(columns={"table": "Bảng nguồn", "input_rows": "Số dòng đầu vào", "valid_rows": "Dòng hợp lệ",
                                      "rejected_or_outside_window": "Dòng loại / ngoài cửa sổ", "missing_cells": "Ô thiếu"}),
             hide_index=True, alt="Kiểm tra số dòng hợp lệ và ô thiếu")
st.subheader("Bảng 2 · Nguồn gốc giá theo coin")
counts = data.prices.groupby(["token", "origin", "status"]).size().rename("Số mốc giá").reset_index()
st.dataframe(counts.rename(columns={"token": "Stablecoin", "origin": "Nguồn gốc chi tiết", "status": "Trạng thái"}),
             hide_index=True, alt="Nguồn và số mốc giá từng stablecoin")
st.subheader("Hình 1 · Giá lịch sử quan sát")
st.line_chart(data.prices.pivot(index="ts_utc", columns="token", values="price_usd"), x_label="Thời gian (UTC)",
              y_label="USD / token", alt="Giá lịch sử DAI, USDC và USDT")
st.subheader("Hình 2 · Số dư pool lịch sử")
st.line_chart(data.states.set_index("ts_utc")[["bal_DAI", "bal_USDC", "bal_USDT"]].rename(columns=lambda c: c.removeprefix("bal_")),
              x_label="Thời gian (UTC)", y_label="Token", alt="Số dư token lịch sử trong 3pool")
st.caption("CACHED = quan sát đã lưu; REAL = quan sát mới từ API; ESTIMATED = suy ra/ước lượng; SIMULATED = kết quả mô hình.")
if st.button("Cập nhật giá qua collector gốc", key="refresh_prices", icon=":material/refresh:"):
    with st.spinner("Đang cập nhật giá; khi API lỗi sẽ giữ cache hợp lệ…"):
        notes = refresh_prices(base, data)
    cached_data.clear()
    st.session_state.refresh_notes = notes
    st.rerun()
for note in st.session_state.get("refresh_notes", []):
    st.info(note)
