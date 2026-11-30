"""Run with .venv/Scripts/python.exe -m streamlit run app.py."""
import streamlit as st
from abm.ui import initialize

st.set_page_config(page_title="Stablecoin lab · Curve 3pool", page_icon=":material/account_balance:", layout="wide")
initialize()
page = st.navigation([
    st.Page("app_pages/home.py", title="Trang chủ & thuật ngữ", icon=":material/menu_book:", default=True,
            help="Giải thích tác tử, kịch bản, tham số, chỉ số và cách đọc kết quả."),
    st.Page("app_pages/recovery.py", title="Chạy kịch bản · 240 giờ", icon=":material/science:",
            help="Chạy kịch bản đã chọn; xem giá, token trong pool và thời gian phục hồi trung bình."),
    st.Page("app_pages/data.py", title="Dữ liệu nền", icon=":material/database:",
            help="Xem biểu đồ đủ 695 giờ dữ liệu gốc, nguồn gốc và cập nhật giá qua collector gốc."),
], position="top")
with st.sidebar:
    st.header("Stablecoin lab", anchor=False)
    st.caption("DAI · USDC · USDT | Curve 3pool · Ethereum")
    st.markdown("**Quy trình**\n\n1. Hiểu chỉ số\n2. Chọn và chạy kịch bản\n3. Đọc biểu đồ và đánh giá")
    if st.session_state.recovery_study is not None:
        st.success(f"Đã hoàn tất {len(st.session_state.recovery_study.results)} lượt chạy trong thiết kế hiện tại.")
    st.caption("Một bước = một giờ. Kết quả được gắn nhãn SIMULATED.")
page.run()
