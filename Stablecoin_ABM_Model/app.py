"""Run with .venv/Scripts/python.exe -m streamlit run app.py."""
import streamlit as st
from abm.ui import initialize

st.set_page_config(page_title="Stablecoin lab · Curve 3pool", page_icon=":material/account_balance:", layout="wide")
initialize()
page = st.navigation([
    st.Page("app_pages/home.py", title="Trang chủ & thuật ngữ", icon=":material/menu_book:", default=True,
            help="Giải thích tác tử, kịch bản, tham số, chỉ số và cách đọc kết quả."),
    st.Page("app_pages/experiment.py", title="Chạy kịch bản", icon=":material/science:",
            help="Tự nạp tham số theo kịch bản; chạy riêng lẻ hoặc nhiều kịch bản cùng baseline."),
    st.Page("app_pages/results.py", title="Kết quả & đánh giá", icon=":material/analytics:",
            help="So sánh biểu đồ, nhận xét tự động theo số liệu và tải kết quả."),
    st.Page("app_pages/data.py", title="Dữ liệu nền", icon=":material/database:",
            help="Kiểm tra dữ liệu lịch sử, nguồn gốc và cập nhật giá qua collector gốc."),
], position="top")
with st.sidebar:
    st.header("Stablecoin lab", anchor=False)
    st.caption("DAI · USDC · USDT | Curve 3pool · Ethereum")
    st.markdown("**Quy trình**\n\n1. Hiểu chỉ số\n2. Chọn và chạy kịch bản\n3. Đọc biểu đồ và đánh giá")
    if st.session_state.experiment is not None:
        results, _ = st.session_state.experiment
        st.success(f"Phiên hiện tại: {len(results)} lần chạy đã hoàn tất.")
    st.caption("Một bước = một giờ. Kết quả được gắn nhãn SIMULATED.")
page.run()
