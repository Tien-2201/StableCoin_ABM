"""Consistent chart styling; data preparation stays independently testable."""
import altair as alt
import pandas as pd
from . import TOKENS


def line(frame, x, y, series, *, peg=False, zero=False, height=300):
    chart = alt.Chart(frame).mark_line().encode(
        x=alt.X(f"{x}:T" if x == "UTC" else f"{x}:Q"),
        y=alt.Y(f"{y}:Q", scale=alt.Scale(zero=zero)),
        color=alt.Color(f"{series}:N"),
        tooltip=[x, series, alt.Tooltip(f"{y}:Q", format=",.6f")])
    if peg:
        rule = alt.Chart(pd.DataFrame({y: [1.]})).mark_rule(color="#64748b", strokeDash=[6, 4]).encode(y=f"{y}:Q")
        chart = chart + rule
    return chart.properties(height=height).interactive()


def price_comparison(results):
    records = []
    for result in results:
        for coin in TOKENS:
            frame = result.hourly
            series = [("Lịch sử · giá ngoài", f"historical_{coin}"),
                      ("Mô phỏng · kịch bản", f"pool_price_{coin}")]
            for source, column in series:
                records.append(pd.DataFrame({"Giờ": frame.elapsed_hours, "UTC": frame.ts_utc,
                    "Coin": coin, "Đường giá": source, "Giá (USD)": frame[column]}))
    # Average across seeds; preserve hourly timestamps and never extrapolate.
    return pd.concat(records).groupby(["Giờ", "UTC", "Coin", "Đường giá"], as_index=False)["Giá (USD)"].mean()


def hourly_series(results, columns, unit):
    frames = []
    for result in results:
        h = result.hourly
        f = h[["elapsed_hours", *columns]].rename(columns={"elapsed_hours": "Giờ", **columns})
        frames.append(f.melt("Giờ", var_name="Chỉ số", value_name=unit))
    return pd.concat(frames).groupby(["Giờ", "Chỉ số"], as_index=False)[unit].mean()


def baseline_comparison(results, scenario_column, base_frame, base_column, unit, base_label):
    modeled = hourly_series(results, {scenario_column: "Kịch bản"}, unit)
    observed = pd.DataFrame({"Giờ": base_frame.elapsed_hours, "Chỉ số": base_label, unit: base_frame[base_column]})
    return pd.concat([observed, modeled], ignore_index=True)
