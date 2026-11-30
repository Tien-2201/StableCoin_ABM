import pandas as pd
import streamlit as st
from abm.catalog import METRICS, PARAMETERS, SCENARIOS
from abm.scenarios import presets
from abm.ui import parameter_table

st.title("Giới thiệu về mô hình", icon=":material/menu_book:")
st.caption("Từ dữ liệu lịch sử đến thí nghiệm dòng vốn và lan truyền rủi ro trong Curve 3pool.")
with st.container(border=True):
    st.markdown("### Câu hỏi nghiên cứu")
    st.markdown("Khi một stablecoin mất peg, Holder chuyển sang coin khác, LP rút thanh khoản và Arbitrageur giao dịch, số dư pool, dòng vốn và giá thay đổi ra sao?")
    st.markdown("Giá và số dư giờ 0 lấy từ dữ liệu gốc. Sốc bán, LP rút và chiết khấu do lo ngại quy đổi tăng dần qua 6 giờ đầu. Sau mốc hỗ trợ, chiết khấu giảm dần.")
    if st.button("Chọn kịch bản và chạy mô hình 240 giờ", type="primary", icon=":material/science:"):
        st.switch_page("app_pages/recovery.py")
for col, title, text in zip(st.columns(3),
    [":material/person: Holder", ":material/water_drop: LP", ":material/swap_horiz: Arbitrageur"],
    ["Người nắm giữ token. Chọn giữ hoặc đổi coin theo động lượng giá, lệch peg và mức ngại rủi ro; bị giới hạn bởi số dư ví.",
     "Liquidity Provider: nhà cung cấp thanh khoản. Sở hữu cổ phần pool, có thể gửi hoặc rút theo rủi ro và lợi suất phí.",
     "Tác tử kinh doanh chênh lệch giá. Mua ngoài, swap qua pool và bán ngoài khi có lãi sau phí/gas; vốn USD hữu hạn."]):
    with col.container(border=True):
        st.subheader(title)
        st.markdown(text)
section = st.segmented_control("Tra cứu", ["Chỉ số kết quả", "Tham số kịch bản", "Danh mục kịch bản", "Cơ chế & nguồn gốc"],
                               default="Chỉ số kết quả", key="home_section", persist_state="session")
if section == "Chỉ số kết quả":
    st.subheader("Bảng 1 · Ký hiệu và cách đọc chỉ số")
    query = st.text_input("Tìm chỉ số hoặc thuật ngữ", placeholder="Ví dụ: LP, trượt giá, dòng vốn…", key="glossary_search")
    frame = pd.DataFrame([{"Chỉ số / ký hiệu": v[0], "Đơn vị hiển thị": v[1], "Ý nghĩa và lưu ý": v[2]} for v in METRICS.values()])
    if query:
        frame = frame.loc[frame.apply(lambda row: query.casefold() in " ".join(row).casefold(), axis=1)]
    st.dataframe(frame, hide_index=True, alt="Từ điển các chỉ số mô phỏng và đơn vị")
    st.info("Dấu dương của dòng vốn là tiền vào pool; dấu âm là ra pool. 0,05 trong CSV tỷ lệ tương ứng 5% trên biểu đồ. Chênh lệch từ 20% đến 25% là +5 điểm phần trăm.")
elif section == "Tham số kịch bản":
    st.subheader("Bảng 2 · Tham số dùng xây dựng kịch bản")
    st.dataframe(pd.DataFrame(PARAMETERS, columns=["Thuật ngữ", "Tên hiển thị / đơn vị", "Cách hiểu"]), hide_index=True,
                 alt="Ý nghĩa tham số mất peg, LP, arbitrage, seed và phục hồi")
elif section == "Danh mục kịch bản":
    st.subheader("Bảng 3 · Bộ kịch bản có sẵn")
    st.dataframe(parameter_table(list(presets().values())), hide_index=True, alt="Các bộ tham số kịch bản có sẵn")
    for key in presets():
        st.markdown(f"**{SCENARIOS[key][0]}** — {SCENARIOS[key][1]}")
else:
    st.subheader("StableSwap và cách vận hành")
    st.latex(r"A n\sum_i x_i + D = A n D + \frac{D^{n+1}}{n^n\prod_i x_i}")
    st.markdown("**DEX** là sàn phi tập trung. **Pool** là bể token dùng để đổi tài sản. **AMM** là cơ chế định giá tự động. **Peg** là mức neo mục tiêu 1 USD. **TVL** là tổng giá trị tài sản trong pool.")
    st.markdown("Giá USDC hướng đến 0,97, 0,92 hoặc 0,85 USD vào giờ 6. Sau đó, giá và số dư tiếp tục thay đổi theo hành vi Holder, LP và Arbitrageur.")
    st.markdown("**Niềm tin C [0;1]** là chỉ số tính trong từng lượt, chung một công thức cho ba mức Nhẹ/Vừa/Cú sốc mạnh. Tất cả coin bắt đầu C=1. Mục tiêu niềm tin = 1 − 0,4×căng thẳng giá − 0,3×tồn kho dư thừa − 0,2×suy giảm thanh khoản − 0,1×hạn chế giao dịch ngoài. Các thành phần được chuẩn hóa về [0;1]; C giảm/phục hồi có độ trễ. Trọng số là giả định, không phải xác suất hay tâm lý đo được. Holder/LP phản ứng theo C; arbitrage chịu điều kiện giao dịch riêng.")
    st.caption("Tham số stress test là ESTIMATED; chưa tái hiện/hiệu chỉnh tháng 3/2023. Thị trường ngoài có hạn mức và chi phí thực thi nhưng chưa có giá ngoài nội sinh hoặc mô hình đổi trả issuer/PSM DAI.")
    st.markdown("**CACHED:** quan sát thật đã lưu. **REAL:** giá vừa nhận từ API. **ESTIMATED:** ước lượng/giả định. **SIMULATED:** kết quả mô hình. Không lấy dữ liệu mô phỏng thay thế quan sát thiếu.")
    st.info("Giá mỗi coin trong pool được quy đổi qua hai coin còn lại theo giá tham chiếu của kịch bản. Mức chiết khấu, lan truyền từ USDC sang DAI, quy tắc LP và vốn tác tử là giả định của thí nghiệm.")
