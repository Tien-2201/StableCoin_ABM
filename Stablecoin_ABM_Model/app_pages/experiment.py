from dataclasses import replace
import streamlit as st
from abm import TOKENS
from abm.catalog import SCENARIOS, scenario_label
from abm.scenarios import presets, Scenario
from abm.simulation import experiment
from abm.ui import context, apply_preset, parameter_table

st.title("Thiết kế và chạy kịch bản", icon=":material/science:")
st.caption("Chọn kịch bản để tự nạp tham số. Mỗi thí nghiệm có baseline đối chứng trên cùng dữ liệu và cùng seed.")
base, data = context()
persist = {"persist_state": "session"}
st.segmented_control("Chế độ chạy", ["Một kịch bản", "Nhiều kịch bản"], key="run_mode", **persist)
batch = st.session_state.run_mode == "Nhiều kịch bản"
if batch:
    names = [name for name in presets() if name != "baseline"]
    if st.button("Chọn tất cả kịch bản", key="select_all"):
        st.session_state.batch_choices = names
    choices = st.multiselect("Kịch bản cần so sánh", names,
                            format_func=scenario_label, key="batch_choices", **persist)
    st.caption("Baseline được thêm một lần. Mỗi kịch bản dùng mức sốc của preset; thời gian và coin chịu sốc bên dưới áp dụng chung.")
else:
    selected = st.selectbox("Chọn kịch bản", list(presets()), format_func=scenario_label,
                            key="scenario_choice", on_change=apply_preset, **persist)
    st.info(SCENARIOS[selected][1], icon=":material/info:")
    st.button("Khôi phục bộ tham số gốc", on_click=apply_preset, key="reset_preset", icon=":material/restart_alt:")
    st.checkbox("Cho phép tùy chỉnh cường độ cú sốc", key="custom", **persist)

with st.container(border=True):
    st.subheader("1 · Bộ tham số đang áp dụng")
    if not batch:
        a, b = st.columns(2)
        with a:
            st.slider("Mất peg (%)", 0.0, 50.0, step=0.5, key="depeg_pct", disabled=not st.session_state.custom,
                      help="Giảm giá coin chịu sốc so với giá lịch sử.", **persist)
            st.slider("LP rút đồng loạt (%)", 0.0, 95.0, step=5.0, key="lp_pct", disabled=not st.session_state.custom,
                      help="Tỷ lệ shares rút một lần; LP có thể tự rút thêm sau đó.", **persist)
        with b:
            st.slider("Áp lực Holder chuyển vốn", 0.0, 1.0, step=0.05, key="migration", disabled=not st.session_state.custom,
                      help="Mức phạt utility, không phải tỷ lệ dòng vốn chắc chắn sẽ chuyển.", **persist)
            st.slider("Cường độ arbitrage (×)", 0.0, 5.0, step=0.05, key="arb_multiplier", disabled=not st.session_state.custom,
                      help="Nhân trần cỡ lệnh, vẫn bị giới hạn bởi vốn và lợi nhuận.", **persist)
    timing = st.columns(3)
    with timing[0]:
        st.number_input("Vị trí giờ bắt đầu trong dữ liệu", 1, len(data.states) - 3, key="start_index", **persist)
        max_steps = len(data.states) - st.session_state.start_index - 1
        if st.session_state.steps > max_steps:
            st.session_state.steps = max_steps
        st.number_input("Thời gian mô phỏng (giờ)", 2, max_steps, key="steps", **persist)
    with timing[1]:
        if st.session_state.shock_step >= st.session_state.steps:
            st.session_state.shock_step = st.session_state.steps - 1
        st.number_input("Giờ bắt đầu cú sốc", 0, st.session_state.steps - 1, key="shock_step", **persist)
        st.number_input("Thời gian duy trì cú sốc (giờ)", 1, len(data.states) - 1, key="duration", **persist)
    with timing[2]:
        st.selectbox("Coin chịu cú sốc", range(3), format_func=lambda i: TOKENS[i], key="token", **persist)
        st.number_input("Hằng số suy giảm đuôi sốc (giờ)", 0.5, 168.0, key="decay_hours", **persist)
    start_ts = data.states.iloc[st.session_state.start_index].ts_utc
    st.caption(f"Khởi tạo tại {start_ts}; tối đa {max_steps} khoảng giờ còn lại. Depeg giảm dần sau giai đoạn duy trì.")

def timed(s):
    return replace(s, shock_step=int(st.session_state.shock_step), duration=int(st.session_state.duration),
                   token=int(st.session_state.token), decay_hours=float(st.session_state.decay_hours))

scenarios = [Scenario()]
if batch:
    scenarios += [timed(presets()[name]) for name in choices]
elif selected != "baseline" or st.session_state.custom:
    stress = timed(presets()[selected])
    if st.session_state.custom:
        stress = replace(stress, name="custom", depeg=st.session_state.depeg_pct / 100,
                         lp_run=st.session_state.lp_pct / 100, migration=st.session_state.migration,
                         arb_multiplier=st.session_state.arb_multiplier)
    scenarios.append(stress)
st.dataframe(parameter_table(scenarios), hide_index=True, alt="Bộ tham số chính xác chuẩn bị chạy")
if len(scenarios) > 1 and st.session_state.shock_step + st.session_state.duration + base.recovery_hours > st.session_state.steps:
    st.warning("Thời gian sau plateau chưa đủ để kiểm tra phục hồi. Bạn vẫn có thể chạy, nhưng phục hồi có thể được ghi là chưa xác nhận.")

with st.expander("2 · Số lần lặp và đặc điểm tác tử", expanded=True):
    a, b, c = st.columns(3)
    with a:
        st.number_input("Seed ban đầu", 0, 1000000, key="seed", **persist)
        st.number_input("Số lần lặp mỗi kịch bản", 1, 30, key="repetitions", **persist)
        st.number_input("Số Holder", 1, 500, key="holders", **persist)
    with b:
        st.number_input("Số LP", 1, 100, key="lps", **persist)
        st.number_input("Số Arbitrageur", 1, 40, key="arbitrageurs", **persist)
        st.number_input("Mức ngại rủi ro Holder", 0.0, 50.0, key="risk_aversion", **persist)
    with c:
        st.number_input("Ngưỡng rủi ro LP", 0.0001, 0.5, format="%.4f", key="lp_risk_threshold", **persist)
        st.slider("Tốc độ LP tự rút mỗi giờ", 0.0, 0.5, step=0.01, key="lp_withdraw_speed", **persist)
        st.slider("Vốn arbitrage / TVL đầu", 0.0, 0.2, step=0.005, key="arb_capital_ratio", **persist)

st.caption(f"Dự kiến {len(scenarios) * st.session_state.repetitions} lần chạy × {st.session_state.steps} giờ. Đổi tham số không tự chạy lại kết quả cũ.")
if st.button("Chạy mô hình và đánh giá", key="run_experiment", type="primary", icon=":material/play_arrow:",
             disabled=batch and not choices):
    try:
        cfg = replace(base, **{key: st.session_state[key] for key in (
            "start_index", "steps", "seed", "holders", "lps", "arbitrageurs", "risk_aversion",
            "lp_risk_threshold", "lp_withdraw_speed", "arb_capital_ratio")})
        bar = st.progress(0.0, text="Chuẩn bị thí nghiệm…")
        def progress(done, total, name):
            bar.progress(done / total, text=f"Đã hoàn tất {done}/{total} · {scenario_label(name)}")
        results, summary = experiment(data, cfg, scenarios, int(st.session_state.repetitions), progress=progress)
        st.session_state.experiment = (results, summary)
        st.session_state.results_visible = [s.name for s in scenarios]
        st.switch_page("app_pages/results.py")
    except (ValueError, ArithmeticError) as exc:
        st.error(f"Không thể chạy thí nghiệm: {exc}")
