"""Shared data access and session state for the single scenario workflow."""
from inspect import signature
import pandas as pd
import streamlit as st
from .config import load_config
from .data import load_data
from .catalog import scenario_label
from .recovery import PROTOCOL
from .scenarios import presets


def dataframe(data, *, alt, **kwargs):
    """Keep table descriptions on Streamlit versions that support them."""
    if "alt" in signature(st.dataframe).parameters:
        kwargs["alt"] = alt
    return st.dataframe(data, **kwargs)


def altair_chart(chart, *, alt, **kwargs):
    """Use Vega's description when Streamlit has no chart alt parameter."""
    if "alt" in signature(st.altair_chart).parameters:
        kwargs["alt"] = alt
    else:
        chart = chart.properties(description=alt)
    return st.altair_chart(chart, **kwargs)


def initialize():
    for key, value in dict(recovery_study=None, study_error=None, study_download=None).items():
        st.session_state.setdefault(key, value)
    saved = st.session_state.recovery_study
    if saved is not None and saved.metadata.get("protocol") != PROTOCOL:
        st.session_state.recovery_study = None
        st.session_state.study_download = None
    st.session_state.pop("study_history", None)
    if st.session_state.get("scenario_choice") is not None and st.session_state.scenario_choice not in presets():
        del st.session_state["scenario_choice"]


@st.cache_data(ttl=300, max_entries=4)
def cached_data(cfg, schema_version=2):
    return load_data(cfg)


def context():
    try:
        cfg = load_config()
        return cfg, cached_data(cfg)
    except (OSError, ValueError, KeyError) as exc:
        st.error(f"Không đọc được dữ liệu: {exc}")
        st.stop()


def parameter_table(scenarios):
    return pd.DataFrame([{"Kịch bản": scenario_label(s.name), "Giá USDC mục tiêu (USD)": s.shock_pool_price,
                          "Giai đoạn tăng sốc (giờ)": s.ramp_hours, "LP rút theo kịch bản (%)": s.lp_run * 100,
                          "Chiết khấu coin chịu sốc (%)": s.market_discount * 100,
                          "Chiết khấu DAI khi USDC chịu sốc (%)": round(s.market_discount * s.dai_spillover * 100, 3),
                          "Điều kiện bất lợi (giờ)": s.duration, "Hạn mức ngoài (×)": s.external_access,
                          "Chờ tiền (giờ)": s.settlement_hours, "Arbitrage (×)": s.arb_multiplier} for s in scenarios])
