"""Deterministic, evidence-based descriptions of simulated outcomes (no API/LLM)."""
from .catalog import scenario_label


def assess(result, baseline=None):
    f, meta = result.hourly, result.metadata
    s = meta["summary"]
    scenario = meta["scenario"]
    cfg = meta["config"]
    depletion = s["max_liquidity_depletion"]
    if depletion >= 0.5:
        level = "Suy giảm thanh khoản lớn"
    elif depletion >= 0.2:
        level = "Suy giảm thanh khoản đáng kể"
    else:
        level = "Suy giảm thanh khoản dưới 20%"
    observations = [
        f"Thanh khoản suy giảm tối đa {depletion:.2%}, cuối kỳ {f.liquidity_depletion.iloc[-1]:.2%}; "
        f"TVL cuối kỳ {f.pool_tvl_usd.iloc[-1]:,.2f} USD.",
        f"Dòng vốn ròng lũy kế {s['net_capital_flow_usd']:,.2f} USD "
        f"({'ròng vào' if s['net_capital_flow_usd'] >= 0 else 'ròng ra'} pool); đây là dòng giao dịch, không phải thay đổi TVL do giá.",
        f"Mất cân bằng tối đa {s['max_imbalance']:.2%}; thay đổi từ cuối giờ đầu đến cuối kỳ "
        f"{(f.pool_imbalance.iloc[-1] - f.pool_imbalance.iloc[0]) * 100:+.2f} đpt.",
        f"Lệch peg của giá pool tối đa {s['max_price_deviation']:.2%}; "
        f"chênh giá pool/thị trường cuối kỳ {f.relative_mispricing.iloc[-1]:.2%}.",
        f"LP rút gộp {s['lp_withdrawal_usd']:,.2f} USD và gửi thêm {f.lp_deposit_usd.sum():,.2f} USD. "
        f"Shares burn lũy kế bằng {s['lp_withdrawal_rate']:.2%} shares đầu; có thể gồm các lần tự rút sau sốc.",
        f"Arbitrage thực hiện {int(f.arbitrage_trades.sum())} vòng, khối lượng {s['arbitrage_volume_usd']:,.2f} USD, "
        f"lợi nhuận ròng mô phỏng {s['arbitrage_profit_usd']:,.2f} USD; "
        f"trượt giá trung bình theo giờ {s['mean_slippage_bps']:.2f} bps (gồm giờ không có swap).",
    ]
    recovery = s["recovery_hours"]
    if scenario["name"] == "baseline":
        observations.append("Kịch bản cơ sở không áp đặt cú sốc, vì vậy không gán thời gian phục hồi.")
    elif recovery is None:
        observations.append("Chưa xác nhận phục hồi chênh giá: cửa sổ quan sát chưa có đủ chuỗi giờ đạt ngưỡng sau plateau cú sốc.")
    else:
        observations.append(f"Phục hồi chênh giá sau {recovery} giờ từ cuối plateau: MP ≤ {cfg['recovery_tolerance']:.2%} "
                            f"trong {cfg['recovery_hours']} giờ liên tiếp. Thanh khoản có thể vẫn suy giảm.")
    comparison = []
    deltas = {}
    if baseline is not None:
        if baseline.metadata["config"]["seed"] != cfg["seed"]:
            raise ValueError("Assessment comparison requires the same seed")
        b = baseline.metadata["summary"]
        for key in ("max_liquidity_depletion", "max_imbalance", "max_price_deviation", "mean_slippage_bps",
                    "net_capital_flow_usd", "arbitrage_volume_usd", "arbitrage_profit_usd"):
            deltas[key] = s[key] - b[key]
        comparison = [
            f"So với baseline cùng seed: suy giảm thanh khoản tối đa {deltas['max_liquidity_depletion'] * 100:+.2f} đpt; "
            f"mất cân bằng tối đa {deltas['max_imbalance'] * 100:+.2f} đpt.",
            f"Lệch peg tối đa {deltas['max_price_deviation'] * 100:+.2f} đpt; "
            f"trượt giá trung bình {deltas['mean_slippage_bps']:+.2f} bps; "
            f"dòng vốn ròng {deltas['net_capital_flow_usd']:+,.2f} USD.",
        ]
    notes = ["Thang mô tả theo suy giảm thanh khoản tối đa: dưới 20%, từ 20% đến dưới 50%, từ 50% trở lên. "
             "Đây là ngưỡng trình bày, không phải xác suất khủng hoảng đã hiệu chỉnh.",
             "Kết quả SIMULATED phụ thuộc quy tắc LP, vốn và sở thích giả định; không phải dự báo hoặc khuyến nghị đầu tư.",
             "Giá pool USD neo theo DAI ngoài thị trường; không suy ra coin lây nhiễm chỉ từ biểu đồ giá USD."]
    if scenario["shock_step"] + scenario["duration"] >= cfg["steps"] and scenario["name"] != "baseline":
        notes.append("Mô phỏng kết thúc trước hoặc ngay cuối plateau; chưa quan sát đủ giai đoạn sau sốc.")
    if cfg["steps"] > 0:
        notes.append(f"Sai số bảo toàn token lớn nhất: {s['max_token_accounting_error']:.3g} token.")
    return dict(scenario=scenario["name"], seed=cfg["seed"], status="SIMULATED", level=level,
                observations=observations, comparison=comparison, paired_deltas=deltas, notes=notes)


def assessment_markdown(report):
    lines = [f"# Đánh giá: {scenario_label(report['scenario'])} · seed {report['seed']}",
             "", f"**{report['level']}** · SIMULATED", ""]
    lines += [f"- {text}" for text in report["observations"] + report["comparison"]]
    lines += ["", "## Cách đọc và giới hạn", ""] + [f"- {text}" for text in report["notes"]]
    return "\n".join(lines) + "\n"
