"""Offline descriptions derived from the same peg metrics used in comparison."""
from .catalog import scenario_label


def assess(result, baseline=None):
    m = result.metadata
    if baseline is not None and baseline.metadata["config"]["seed"] != m["config"]["seed"]:
        raise ValueError("Assessment comparison requires the same seed")
    target = m["coin_metrics"][m["scenario"]["token"]]
    observations = [f"Theo dõi {result.hourly.elapsed_hours.iloc[-1]:g} giờ từ cú sốc đầu kỳ; "
                    f"giá {target['coin']} cuối kỳ {target['final_price']:.6f} USD, lệch 1 USD {target['final_abs_deviation']:.4%}."]
    if not target["eligible"]:
        observations.append("Phiên không mất peg; không tính là phục hồi thành công.")
    elif target["recovered"]:
        observations.append(f"Phục hồi sau {target['recovery_hours']:g} giờ kể từ lần mất peg đầu; "
                            f"giữ trong vùng ±{m['config']['recovery_tolerance']:.2%} đến cuối kỳ, đủ ít nhất {m['config']['recovery_hours']} giờ.")
    else:
        observations.append("Chưa xác nhận phục hồi ổn định đến cuối kỳ; thời gian phục hồi để trống (censored), không gán 0 giờ.")
    comparisons = []
    for other in m["coin_metrics"]:
        if other["is_target"]:
            continue
        observations.append(f"{other['coin']}: giá cuối {other['final_price']:.6f} USD; "
                            f"lệch peg tuyệt đối lớn nhất {other['max_abs_deviation']:.2%}; ngoài peg {other['hours_outside_peg']:g} giờ.")
        if baseline is not None:
            b = next(row for row in baseline.metadata["coin_metrics"] if row["coin"] == other["coin"])
            comparisons.append(f"So cấu hình gốc cùng seed, Δ lệch cuối kỳ {other['coin']}: "
                               f"{100 * (other['final_abs_deviation'] - b['final_abs_deviation']):+.4f} đpt.")
    return dict(scenario=m["scenario"]["name"], seed=m["config"]["seed"], status="SIMULATED",
        level="Phục hồi ổn định đến cuối kỳ" if target["recovered"] else "Chưa phục hồi" if target["eligible"] else "Không mất peg",
        observations=observations, comparison=comparisons, notes=[
            "Giá là báo giá pool DEX quy đổi qua hai coin khác theo giá ngoài lịch sử; không phải giá toàn thị trường.",
            "Nhận xét dựa trên số liệu của phiên; chọn cấu hình và yếu tố ảnh hưởng phải dùng tổng hợp nhiều seed."])


def assessment_markdown(report):
    lines = [f"# {scenario_label(report['scenario'])} · seed {report['seed']}", "", f"**{report['level']}** · SIMULATED", ""]
    lines += [f"- {t}" for t in report["observations"] + report["comparison"] + report["notes"]]
    return "\n".join(lines) + "\n"
