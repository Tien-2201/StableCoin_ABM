import io
import json
import zipfile
import pandas as pd
import streamlit as st
from abm.catalog import METRICS, scenario_label
from abm.assessment import assessment_markdown
from abm.ui import summary_display, parameter_table, show_metric_chart, token_chart
from abm.scenarios import Scenario

st.title("Kết quả và đánh giá kịch bản", icon=":material/analytics:")
st.caption("SIMULATED · Nhận xét tính trực tiếp từ kết quả, không dùng API hoặc câu trả lời tạo sẵn theo tên kịch bản.")
if st.session_state.experiment is None:
    st.info("Chưa có kết quả trong phiên này. Hãy chọn và chạy một hoặc nhiều kịch bản trước.")
    if st.button("Đi tới trang chạy mô hình", type="primary"):
        st.switch_page("app_pages/experiment.py")
    st.stop()

results, summary = st.session_state.experiment
cfg = results[0].metadata["config"]
scenario_records = list({r.metadata["scenario"]["name"]: r.metadata["scenario"] for r in results}.values())
st.caption(f"Kết quả đã chạy: {len(scenario_records)} kịch bản × {summary.seed.nunique()} seed × {cfg['steps']} giờ; "
           f"khởi tạo {results[0].metadata['initial_state_timestamp']}. Các bộ lọc dưới đây không chạy lại mô hình.")
with st.expander("Bộ tham số đã dùng cho kết quả này"):
    st.dataframe(parameter_table([Scenario(**s) for s in scenario_records]), hide_index=True, alt="Tham số thực sự đã dùng")

names = [s["name"] for s in scenario_records]
if "results_visible" not in st.session_state:
    st.session_state.results_visible = names
visible = st.multiselect("Kịch bản hiển thị trên biểu đồ và bảng", names,
                        format_func=scenario_label, key="results_visible")
if not visible:
    st.info("Chọn ít nhất một kịch bản để xem kết quả.")
    st.stop()
filtered = summary.loc[summary.scenario.isin(visible)]
combined = pd.concat([r.hourly for r in results if r.metadata["scenario"]["name"] in visible], ignore_index=True)
averaged = combined.groupby(["step", "scenario"], as_index=False).mean(numeric_only=True)
windows = [s for s in scenario_records if s["name"] in visible]

st.subheader("Bảng 1 · Kết quả tổng hợp của từng lần chạy")
display = summary_display(filtered)
formats = {col: st.column_config.NumberColumn(format="%.2f") for col in display.select_dtypes("number").columns if col != "Seed"}
formats["Sai số token"] = st.column_config.NumberColumn(format="%.3e")
st.dataframe(display, hide_index=True, column_config=formats, alt="Chỉ số kết quả theo kịch bản và seed")
st.caption("Các cột (%) đã nhân 100 để hiển thị. Ô phục hồi trống: không áp dụng cho baseline hoặc chưa xác nhận (xem cột trạng thái). CSV gốc giữ tỷ lệ dạng 0–1.")

metric = st.selectbox("Chọn chỉ số phân tích", list(METRICS), format_func=lambda k: METRICS[k][0], key="results_metric")
st.caption("Đường là trung bình giữa các seed; vùng vàng nhạt đánh dấu plateau cú sốc. Xem phân bố bên dưới để tránh bỏ qua biến động từng lần chạy.")
show_metric_chart(averaged, metric, windows, "comparison_chart")
with st.container(border=True):
    st.subheader("Hình 2 · Tổng quan phản ứng hệ thống")
    a, b = st.columns(2)
    with a:
        show_metric_chart(averaged, "liquidity_depletion", windows, "liquidity_chart")
        show_metric_chart(averaged, "pool_imbalance", windows, "imbalance_chart")
    with b:
        show_metric_chart(averaged, "cumulative_net_flow_usd", windows, "flow_chart")
        show_metric_chart(averaged, "relative_mispricing", windows, "mispricing_chart")

with st.expander("Bảng 2 · Biến động giữa các seed và chênh lệch ghép cặp"):
    stats = filtered.groupby("scenario")[["max_liquidity_depletion", "max_price_deviation", "mean_slippage_bps"]].agg(["mean", "std", "min", "max"])
    stats.index = stats.index.map(scenario_label)
    for col in ("max_liquidity_depletion", "max_price_deviation"):
        stats[col] = stats[col] * 100
    labels = {"max_liquidity_depletion": "Suy giảm thanh khoản (%)", "max_price_deviation": "Lệch peg (%)", "mean_slippage_bps": "Trượt giá (bps)"}
    aggregates = {"mean": "Trung bình", "std": "Độ lệch chuẩn", "min": "Thấp nhất", "max": "Cao nhất"}
    stats.columns = [f"{labels[a]} · {aggregates[b]}" for a, b in stats.columns]
    st.dataframe(stats, alt="Trung bình, độ lệch chuẩn và khoảng giá trị giữa các seed")
    st.caption("Một seed: độ lệch chuẩn để trống. Khoảng min–max không phải khoảng tin cậy.")
    paired = []
    for result in results:
        report = result.metadata["assessment"]
        if report["scenario"] in visible and report["paired_deltas"]:
            d = report["paired_deltas"]
            paired.append({"Kịch bản": scenario_label(report["scenario"]), "Seed": report["seed"],
                           "Δ suy giảm thanh khoản (đpt)": 100 * d["max_liquidity_depletion"],
                           "Δ lệch peg (đpt)": 100 * d["max_price_deviation"],
                           "Δ trượt giá (bps)": d["mean_slippage_bps"],
                           "Δ dòng vốn ròng (USD)": d["net_capital_flow_usd"]})
    if paired:
        st.dataframe(pd.DataFrame(paired), hide_index=True, alt="Chênh lệch stress trừ baseline cùng seed")
        st.caption("Δ = kịch bản − baseline cùng seed; với suy giảm/lệch peg, Δ dương nghĩa là mức cao hơn baseline.")

st.subheader("3 · Đánh giá tự động và chi tiết một lần chạy")
candidates = [r for r in results if r.metadata["scenario"]["name"] in visible]
options = list(range(len(candidates)))
default = next((i for i, r in enumerate(candidates) if r.metadata["scenario"]["name"] != "baseline"), 0)
index = st.selectbox("Lần chạy cần đánh giá", options, index=default,
                     format_func=lambda i: f"{scenario_label(candidates[i].metadata['scenario']['name'])} · seed {candidates[i].metadata['config']['seed']}")
detail = candidates[index]
report = detail.metadata["assessment"]
with st.container(horizontal=True):
    st.metric("Suy giảm thanh khoản tối đa", f"{detail.hourly.liquidity_depletion.max():.2%}", border=True,
              chart_data=detail.hourly.liquidity_depletion.to_list())
    st.metric("Lệch peg giá pool tối đa", f"{detail.hourly.price_deviation.max():.2%}", border=True,
              chart_data=detail.hourly.price_deviation.to_list())
    recovery = detail.metadata["summary"]["recovery_hours"]
    recovery_label = "Không áp dụng" if report["scenario"] == "baseline" else "Chưa xác nhận" if recovery is None else f"{recovery} giờ"
    st.metric("Phục hồi chênh giá", recovery_label, border=True)
with st.container(border=True):
    st.subheader(report["level"], icon=":material/description:")
    for text in report["observations"] + report["comparison"]:
        st.markdown(f"- {text}")
    with st.expander("Cách phân loại và giới hạn của đánh giá"):
        for text in report["notes"]:
            st.markdown(f"- {text}")

token_chart(detail.hourly, "pool_price_", "Hình 3 · Giá trong pool theo coin", "USD / token · neo DAI ngoài thị trường")
token_chart(detail.hourly, "market_", "Hình 4 · Giá thị trường sau điều chỉnh cú sốc", "USD / token")
token_chart(detail.hourly, "flow_", "Hình 5 · Dòng token ròng vào pool", "Token / giờ · dương vào, âm ra")
token_chart(detail.hourly, "balance_", "Hình 6 · Số dư thanh khoản từng coin", "Token")

with st.expander("Bảng 3 · Nhật ký giao dịch và cấu hình chi tiết"):
    transactions = detail.transactions.tail(200).copy()
    if "kind" in transactions:
        transactions["kind"] = transactions.kind.replace({"holder": "Holder đổi coin", "arbitrage": "Arbitrage",
                                                           "lp_withdraw": "LP rút", "lp_deposit": "LP gửi"})
    transactions = transactions.rename(columns={"step": "Bước (từ 0)", "ts_utc": "Thời điểm cuối giờ UTC", "kind": "Hoạt động", "agent_id": "Tác tử",
        "sold_token": "Coin bán", "bought_token": "Coin nhận", "dx": "Lượng bán (token)", "dy": "Lượng nhận (token)",
        "slippage_bps": "Trượt giá (bps)", "fee_usd": "Phí pool (USD)", "profit_usd": "Lãi arb ròng (USD)",
        "amount_usd": "Giá trị LP (USD)", "status": "Nguồn", "i": "Mã coin bán", "j": "Mã coin nhận",
        "amount_DAI": "Lượng LP DAI", "amount_USDC": "Lượng LP USDC", "amount_USDT": "Lượng LP USDT"})
    st.dataframe(transactions, hide_index=True, alt="200 hoạt động tác tử gần nhất")
    st.json(detail.metadata, expanded=False)

st.subheader("4 · Tải kết quả và nhận xét")
with st.container(horizontal=True):
    st.download_button("CSV bảng so sánh", summary.to_csv(index=False), "comparison.csv", "text/csv")
    st.download_button("CSV chuỗi đang hiển thị", combined.to_csv(index=False), "simulated_hourly.csv", "text/csv")
    st.download_button("CSV giao dịch đang xem", detail.transactions.to_csv(index=False), "transactions.csv", "text/csv")
    st.download_button("Nhận xét lần chạy (Markdown)", assessment_markdown(report), "assessment.md", "text/markdown")
    st.download_button("Cấu hình và đánh giá (JSON)", json.dumps(detail.metadata, ensure_ascii=False, indent=2, default=str), "metadata.json", "application/json")
bundle = io.BytesIO()
with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("comparison.csv", summary.to_csv(index=False))
    for result in results:
        folder = f"{result.metadata['scenario']['name']}_seed_{result.metadata['config']['seed']}"
        archive.writestr(f"{folder}/assessment.md", assessment_markdown(result.metadata["assessment"]))
        archive.writestr(f"{folder}/metadata.json", json.dumps(result.metadata, ensure_ascii=False, indent=2, default=str))
st.download_button("Tải toàn bộ đánh giá của thí nghiệm", bundle.getvalue(), "experiment_assessments.zip", "application/zip", icon=":material/download:")
