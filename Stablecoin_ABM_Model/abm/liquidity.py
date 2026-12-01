"""Liquidity comparisons at fixed opening prices."""
import pandas as pd


def liquidity_comparison(results, baseline_results):
    """Compare reserves at opening prices, expressed as percent of opening value."""
    columns = {}
    for label, runs in (("Kịch bản", results), ("Base mô phỏng", baseline_results)):
        series = [r.hourly.set_index("elapsed_hours").liquidity_depletion for r in runs]
        columns[label] = (1 - pd.concat(series, axis=1).mean(axis=1)) * 100
    frame = pd.DataFrame(columns).rename_axis("Giờ").reset_index()
    frame["Thay đổi kịch bản (%)"] = frame["Kịch bản"] - 100
    return frame
