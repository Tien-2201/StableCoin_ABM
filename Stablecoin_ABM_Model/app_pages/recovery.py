from dataclasses import replace
import pandas as pd
import streamlit as st
from abm import TOKENS
from abm.catalog import scenario_label, SCENARIOS
from abm.scenarios import presets
from abm.recovery import study, HORIZON, mode_label
from abm.plots import line, price_comparison, hourly_series, baseline_comparison
from abm.liquidity import liquidity_comparison
from abm.ui import context, altair_chart, dataframe

st.title(f"Chạy kịch bản · {HORIZON} giờ", icon=":material/science:")
st.caption("Ba mức: Nhẹ · Vừa · Cú sốc mạnh. Chọn mức rồi bấm Chạy mô hình để xem giá và lượng token ba coin trong pool.")
st.caption("Kịch bản giả định theo cơ chế của cú sốc SVB tháng 3/2023, chạy trên trạng thái Curve 3pool trong bộ dữ liệu nền.")
base, data = context()
with st.form("scenario_form"):
    cases = presets()
    selected = st.selectbox("Chọn kịch bản USDC", list(cases), index=None, placeholder="Chọn kịch bản…",
        format_func=lambda name: f"{scenario_label(name)} · {cases[name].shock_pool_price:.2f} USD",
        key="scenario_choice", persist_state="session")
    a, b = st.columns(2)
    with a:
        confidence_on = st.checkbox("Bật cơ chế niềm tin", value=base.enable_confidence,
            key="confidence_enabled", persist_state="session",
            help="Holder và LP ghi nhớ chiết khấu thị trường của từng coin. Ký ức chỉ tác động khi rủi ro ghi nhớ cao hơn mức đã phản ánh trong giá pool.")
    with b:
        market_on = st.checkbox("Giới hạn thị trường ngoài", value=base.enable_external_market,
            key="market_enabled", persist_state="session",
            help="Bật hạn mức chung, chi phí thực thi ngoài và vốn chờ thanh toán. Tắt: thị trường ngoài lý tưởng, không hạn mức/impact/độ trễ.")
    st.caption("Hai tùy chọn thay đổi hành vi và khả năng thực thi. Cú sốc giá tham chiếu ngoài áp dụng cho cả hai chế độ.")
    with st.expander("Thiết lập chạy", expanded=False):
        b, c = st.columns(2)
        with b:
            repetitions = st.number_input("Số lượt lặp", 3, 30, 3, key="study_repetitions", persist_state="session")
        with c:
            seed = st.number_input("Seed đầu tiên", 0, 1000000, base.seed, key="study_seed", persist_state="session")
        st.caption(f"Mỗi lượt {HORIZON} giờ, chỉ đổi seed. Peg: 1 USD ±{base.recovery_tolerance:.2%}; "
                   f"phục hồi khi giữ peg ít nhất {base.recovery_hours} giờ liên tục đến cuối kỳ.")
    submitted = st.form_submit_button("Chạy mô hình", key="run_model", type="primary")
if submitted:
    if selected is None:
        st.warning("Hãy chọn kịch bản trước khi chạy.")
    else:
        st.session_state.study_error = None
        try:
            cfg = replace(base, seed=int(seed), enable_confidence=bool(confidence_on), enable_external_market=bool(market_on))
            case = cases[selected]
            bar = st.progress(0., text="Đang chạy mô hình…")
            def progress(done, total, label):
                bar.progress(done / total, text=f"{done}/{total} · {label}")
            result = study(data, cfg, [case], int(repetitions), progress=progress)
            result.export(base.runtime_dir / "scenarios" / result.metadata["study_id"])
            st.session_state.recovery_study = result
            st.session_state.study_download = result.archive()
        except (ValueError, ArithmeticError, OSError) as exc:
            st.session_state.study_error = str(exc)

if st.session_state.study_error:
    st.error(f"Không thể hoàn tất lượt mới: {st.session_state.study_error}")
research = st.session_state.recovery_study
if research is None:
    st.info("Chọn kịch bản, các cơ chế cần dùng rồi bấm Chạy mô hình. Dữ liệu lịch sử đủ 695 giờ ở trang Dữ liệu nền.")
    st.stop()
# Always label/render the saved result, never the unsubmitted form selection.
selected = research.metadata["scenarios"][0]["name"]
result_config = research.metadata["config"]
st.subheader(f"Kết quả lần chạy gần nhất · {scenario_label(selected)}")
st.caption(mode_label(result_config))

runs = research.runs(selected)
case = runs[0].metadata["scenario"]
observed = research.observed_baseline
st.caption(f"{SCENARIOS[selected][1]} Áp lực tăng trong {case['ramp_hours']} giờ đầu, "
           f"với mục tiêu USDC {case['shock_pool_price']:.2f} USD.")
row = research.summary.loc[research.summary.is_target].iloc[0]
a, b = st.columns(2)
a.metric("USDC phục hồi ổn định", f"{int(row.recovered_sessions)}/{len(runs)} lượt", border=True)
b.metric("Thời gian phục hồi trung bình",
         "—" if pd.isna(row.mean_recovery_hours) else f"{row.mean_recovery_hours:.1f} giờ", border=True)
st.caption(f"Đường kịch bản là trung bình {len(runs)} lượt. Thời gian phục hồi tính từ lần ra khỏi vùng peg đầu tiên.")

prices_tab, pool_tab, liquidity_tab, activity_tab = st.tabs(["Giá", "Số dư Curve 3pool", "Thanh khoản", "LP và arbitrage"])
with prices_tab:
    comparison = price_comparison(runs)
    for token in TOKENS:
        st.markdown(f"**Giá {token}**")
        altair_chart(line(comparison.loc[comparison.Coin == token], "Giờ", "Giá (USD)", "Đường giá"),
            key=f"comparison_{token}", alt=f"Giá {token} lịch sử và giá kịch bản cùng giờ")

with pool_tab:
    for token in TOKENS:
        st.markdown(f"**Số dư {token}**")
        frame = baseline_comparison(runs, f"balance_{token}", observed, f"bal_{token}", "Số lượng token", "Base quan sát")
        altair_chart(line(frame, "Giờ", "Số lượng token", "Chỉ số"),
            key=f"pool_{token}", alt=f"Số dư {token} của pool lịch sử và kịch bản")

with liquidity_tab:
    st.subheader(f"Biến động thanh khoản · 0–{HORIZON} giờ")
    st.caption("SIMULATED · Giá trị dự trữ token được tính theo giá cố định tại giờ 0. "
               "Mức 100% là quy mô ban đầu; dưới 100% là suy giảm, trên 100% là tăng.")
    liquidity = liquidity_comparison(runs, research.baseline_results)
    max_depletion = sum(r.hourly.liquidity_depletion.max() for r in runs) / len(runs) * 100
    final_change = liquidity["Thay đổi kịch bản (%)"].iloc[-1]
    a, b = st.columns(2)
    a.metric("Suy giảm thanh khoản tối đa (TB)", f"{max_depletion:.2f}%", border=True,
             help="Lấy mức suy giảm sâu nhất của từng lượt chạy, rồi tính trung bình các lượt.")
    b.metric("Thay đổi thanh khoản cuối kỳ (TB)", f"{final_change:+.3f}%", border=True,
             help="So với giờ 0: dấu âm là giảm, dấu dương là tăng.")
    unit = "Thanh khoản còn lại (% ban đầu)"
    curve = liquidity.melt("Giờ", value_vars=["Base mô phỏng", "Kịch bản"],
                           var_name="Chỉ số", value_name=unit)
    altair_chart(line(curve, "Giờ", unit, "Chỉ số", zero=True), key="liquidity_comparison",
                 alt="Thanh khoản còn lại theo giá cố định ban đầu trong 240 giờ: kịch bản và base mô phỏng không sốc")
    st.caption(f"Mỗi đường là trung bình {len(runs)} lượt theo từng giờ. Base mô phỏng không có cú sốc, "
               "cùng seed và cấu hình. Mức suy giảm tối đa trung bình có thể khác mức thấp nhất của đường trung bình.")
    st.info("Chỉ số phản ánh thay đổi dự trữ do cả swap và LP nạp/rút. "
            "Đây không phải TVL theo giá thị trường hiện tại và chưa đo đầy đủ trượt giá hay mất cân bằng từng coin.")
    details = liquidity.rename(columns={"Kịch bản": "Thanh khoản kịch bản (% ban đầu)",
                                        "Base mô phỏng": "Thanh khoản base mô phỏng (% ban đầu)"})
    with st.expander("Số liệu thanh khoản từng giờ"):
        dataframe(details, hide_index=True, alt="241 mốc thanh khoản từ giờ 0 đến giờ 240")
        st.download_button("Tải số liệu thanh khoản (CSV)", details.to_csv(index=False).encode("utf-8-sig"),
                           f"{research.metadata['study_id']}_liquidity.csv", "text/csv", key="download_liquidity")

with activity_tab:
    st.caption("Base LP lấy từ các giao dịch nạp/rút quan sát. Base arbitrage là lượt chạy cùng seed và cấu hình "
               "khi không có cú sốc, vì dữ liệu nền chưa phân loại riêng giao dịch arbitrage.")
    for label, key, column in [("LP nạp", "add", "lp_deposit_usd"), ("LP rút", "remove", "lp_withdrawal_usd")]:
        st.markdown(f"**{label}**")
        frame = baseline_comparison(runs, column, observed, f"lp_{key}_usd", "USD/giờ", "Base quan sát")
        altair_chart(line(frame, "Giờ", "USD/giờ", "Chỉ số", zero=True), key=f"lp_{key}",
            alt=f"Giá trị {label} theo giờ của dữ liệu gốc và kịch bản")
    st.markdown("**Khối lượng arbitrage qua pool**")
    volume = "USD/giờ"
    arb_column = "arbitrage_volume_usd"
    baseline = hourly_series(research.baseline_results, {arb_column: "Base mô phỏng"}, volume)
    stressed = hourly_series(runs, {arb_column: "Kịch bản"}, volume)
    altair_chart(line(pd.concat([baseline, stressed]), "Giờ", volume, "Chỉ số", zero=True),
        key="arb_activity", alt="Khối lượng arbitrage theo giờ của lượt chạy không sốc và kịch bản")

for text in research.conclusion(selected)[1:]:
    st.markdown(f"- {text}")
st.download_button("Tải kết quả và dữ liệu so sánh", st.session_state.study_download,
                   f"{research.metadata['study_id']}.zip", "application/zip")
