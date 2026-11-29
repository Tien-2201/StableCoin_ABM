"""Shared UI state, readable tables and chart builders."""
import altair as alt
import pandas as pd
import streamlit as st
from .config import load_config
from .data import load_data
from .scenarios import presets
from .catalog import METRICS, scenario_label


def apply_preset():
    s = presets()[st.session_state.scenario_choice]
    st.session_state.update(dict(shock_step=s.shock_step, duration=s.duration, token=s.token,
                                depeg_pct=s.depeg * 100, lp_pct=s.lp_run * 100,
                                migration=s.migration, arb_multiplier=s.arb_multiplier,
                                decay_hours=s.decay_hours, custom=False))


def initialize():
    cfg = load_config()
    defaults = dict(experiment=None, scenario_choice="depeg_1pct", run_mode="Một kịch bản",
                    start_index=cfg.start_index, steps=cfg.steps, seed=cfg.seed, repetitions=1,
                    holders=cfg.holders, lps=cfg.lps, arbitrageurs=cfg.arbitrageurs,
                    batch_choices=["depeg_5pct", "lp_run_50pct", "combined"],
                    risk_aversion=cfg.risk_aversion, lp_risk_threshold=cfg.lp_risk_threshold,
                    lp_withdraw_speed=cfg.lp_withdraw_speed, arb_capital_ratio=cfg.arb_capital_ratio)
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    if "depeg_pct" not in st.session_state:
        apply_preset()


@st.cache_data(ttl=300, max_entries=4)
def cached_data(cfg):
    return load_data(cfg)


def context():
    try:
        cfg = load_config()
        return cfg, cached_data(cfg)
    except (OSError, ValueError, KeyError) as exc:
        st.error(f"Không đọc được dữ liệu: {exc}")
        st.info("Kiểm tra đường dẫn STABLECOIN_DATA_DIR hoặc config.toml.")
        st.stop()


def parameter_table(scenarios):
    return pd.DataFrame([{"Kịch bản": scenario_label(s.name), "Coin chịu sốc": ("DAI", "USDC", "USDT")[s.token],
                          "Mất peg (%)": s.depeg * 100, "LP rút một lần (%)": s.lp_run * 100,
                          "Áp lực chuyển vốn": s.migration, "Arbitrage (×)": s.arb_multiplier,
                          "Giờ bắt đầu": s.shock_step, "Thời gian sốc (giờ)": s.duration,
                          "Suy giảm đuôi sốc (giờ)": s.decay_hours} for s in scenarios])


SUMMARY_COLUMNS = {
    "scenario": "Kịch bản", "seed": "Seed", "status": "Nguồn kết quả",
    "net_capital_flow_usd": "Dòng vốn ròng (USD)", "max_imbalance": "Mất cân bằng tối đa (%)",
    "max_liquidity_depletion": "Suy giảm thanh khoản tối đa (%)", "max_price_deviation": "Lệch peg tối đa (%)",
    "mean_slippage_bps": "Trượt giá TB (bps)", "lp_withdrawal_usd": "LP rút gộp (USD)",
    "lp_withdrawal_rate": "Shares LP đã rút (%)", "arbitrage_volume_usd": "Khối lượng arb (USD)",
    "arbitrage_profit_usd": "Lợi nhuận arb (USD)", "recovery_hours": "Phục hồi chênh giá (giờ)",
    "recovery_censored": "Chưa xác nhận phục hồi", "max_token_accounting_error": "Sai số token",
}
PERCENT_SUMMARY = ("max_imbalance", "max_liquidity_depletion", "max_price_deviation", "lp_withdrawal_rate")


def summary_display(frame):
    frame = frame.copy()
    frame["scenario"] = frame.scenario.map(scenario_label)
    for col in PERCENT_SUMMARY:
        frame[col] *= 100
    return frame.rename(columns=SUMMARY_COLUMNS)


def line_chart(frame, metric, scenarios):
    """Pure builder: fraction→percent conversion and shaded shock window."""
    title, unit, _ = METRICS[metric]
    plotted = frame[["step", "scenario", metric]].copy()
    plotted["Giờ mô phỏng"] = plotted.step + 1
    plotted["Kịch bản"] = plotted.scenario.map(scenario_label)
    plotted["Giá trị"] = plotted[metric] * (100 if unit == "%" else 1)
    curve = alt.Chart(plotted).mark_line().encode(
        x=alt.X("Giờ mô phỏng:Q", title="Giờ mô phỏng · cuối mỗi khoảng giờ"),
        y=alt.Y("Giá trị:Q", title=f"{title} ({unit})", scale=alt.Scale(zero=False)),
        color=alt.Color("Kịch bản:N", title="Kịch bản"),
        tooltip=["Kịch bản:N", "Giờ mô phỏng:Q", alt.Tooltip("Giá trị:Q", format=",.4f")],
    )
    windows = pd.DataFrame([dict(start=s["shock_step"], end=s["shock_step"] + s["duration"])
                            for s in scenarios if s["name"] != "baseline"]).drop_duplicates()
    if not windows.empty:
        shade = alt.Chart(windows).mark_rect(color="#f59e0b", opacity=0.09).encode(x="start:Q", x2="end:Q")
        curve = shade + curve
    return curve.properties(height=300)


def show_metric_chart(frame, metric, scenarios, key):
    title, unit, explanation = METRICS[metric]
    st.subheader(title)
    st.caption(explanation)
    st.altair_chart(line_chart(frame, metric, scenarios), key=key, alt=f"{title} theo giờ, đơn vị {unit}")


def token_chart(frame, prefix, title, unit):
    st.subheader(title)
    values = frame[["step"] + [f"{prefix}{t}" for t in ("DAI", "USDC", "USDT")]].copy()
    values = values.rename(columns={f"{prefix}{t}": t for t in ("DAI", "USDC", "USDT")})
    values["Giờ mô phỏng"] = values.pop("step") + 1
    st.line_chart(values, x="Giờ mô phỏng", y=["DAI", "USDC", "USDT"], y_label=unit, alt=title)
