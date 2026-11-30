"""Run each supplied scenario as-is; repeat seeds and summarize, without tuning."""
from dataclasses import dataclass, replace, asdict
from pathlib import Path
import hashlib
import io
import json
import math
import zipfile
import pandas as pd
from .simulation import run
from .scenarios import Scenario
from .recovery_metrics import aggregate_sessions
from .catalog import scenario_label
from . import TOKENS

HORIZON = 240
PROTOCOL = "trust_memory240_v6"


def json_text(value):
    def clean(v):
        if isinstance(v, dict):
            return {str(k): clean(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [clean(x) for x in v]
        if hasattr(v, "item"):
            return clean(v.item())
        if isinstance(v, float) and not math.isfinite(v):
            return None
        return str(v) if isinstance(v, Path) else v
    return json.dumps(clean(value), ensure_ascii=False, indent=2, allow_nan=False)


def study_config(dataset, cfg):
    start = pd.Timestamp(dataset.window["start_utc"])
    expected = pd.date_range(start, periods=HORIZON + 1, freq="h")
    actual = pd.DatetimeIndex(dataset.states.ts_utc.iloc[:HORIZON + 1])
    if not actual.equals(expected):
        raise ValueError(f"Scenario requires {HORIZON + 1} contiguous real timestamps for {HORIZON} hours; missing data are not filled")
    return replace(cfg, start_index=0, steps=HORIZON)


@dataclass
class Study:
    results: list
    sessions: pd.DataFrame
    summary: pd.DataFrame
    metadata: dict
    baseline_results: list
    observed_baseline: pd.DataFrame

    def runs(self, scenario):
        return [r for r in self.results if r.metadata["scenario"]["name"] == scenario]

    def conclusion(self, scenario):
        rows = self.summary.loc[self.summary.scenario == scenario]
        target = rows.loc[rows.is_target].iloc[0]
        if not target.eligible_sessions:
            recovery = "Coin mục tiêu duy trì peg trong tất cả lượt; không phát sinh phiên cần phục hồi."
        elif not target.recovered_sessions:
            recovery = f"Coin mục tiêu chưa phục hồi ổn định trong {HORIZON} giờ ở {int(target.eligible_sessions)} lượt từng mất peg."
        else:
            recovery = (f"Coin mục tiêu phục hồi {int(target.recovered_sessions)}/{int(target.eligible_sessions)} lượt từng mất peg; "
                        f"trung bình {target.mean_recovery_hours:.2f} giờ trong các lượt phục hồi thành công.")
        deviations = "; ".join(f"{r.coin}: {r.mean_max_abs_deviation:.2%}" for _, r in rows.iterrows())
        runs = self.runs(scenario)
        liquidity_loss = sum(float(r.hourly.liquidity_depletion.iloc[-1]) for r in runs) / len(runs)
        liquidity_text = "trên 99,99%" if liquidity_loss > .9999 else f"{liquidity_loss:.2%}"
        changes = "; ".join(f"{coin} {sum(r.hourly[f'balance_{coin}'].iloc[-1] - r.metadata['initial_balances'][coin] for r in runs)/len(runs):+,.0f}"
                            for coin in TOKENS)
        return [recovery,
                f"Lệch peg lớn nhất trung bình: {deviations}. Coin mục tiêu cuối giờ {HORIZON} lệch trung bình {target.mean_final_abs_deviation:.3%}.",
                f"Số dư token cuối kỳ so trước sốc (TB): {changes}. Thanh khoản giảm {liquidity_text} theo giá cố định. Thay đổi này gồm cả swap và LP, không chỉ chuyển đổi giữa coin."]

    def report(self):
        lines = [f"# Kết quả mô phỏng kịch bản · {HORIZON} giờ", "", mode_label(self.metadata["config"]), ""]
        for case in self.metadata["scenarios"]:
            lines += [f"## {scenario_label(case['name'])}", ""]
            if case["shock_pool_price"] is not None:
                hour = case["ramp_hours"]
                runs = self.runs(case["name"])
                quotes = ", ".join(f"{coin} {sum(r.hourly.iloc[hour][f'pool_price_{coin}'] for r in runs)/len(runs):.4f} USD" for coin in TOKENS)
                lines += [f"- Báo giá trung bình ở cuối giai đoạn tăng sốc (giờ {hour}) gồm {quotes}."]
            lines += [f"- {text}" for text in self.conclusion(case["name"])] + [""]
        lines += ["Giữ đúng tham số kịch bản; chỉ thay seed giữa các lượt. Biểu đồ dùng trung bình tất cả seed.",
                  f"Thời gian phục hồi chỉ tính lượt từng mất peg và giữ peg đủ thời gian đến cuối giờ {HORIZON}; lượt chưa phục hồi để trống.",
                  "Giá lịch sử là giá ngoài đã tải về; giá mô phỏng là báo giá pool DEX. Dữ liệu gốc đầy đủ 695 giờ ở trang dữ liệu."]
        lines += ["Kịch bản bắt đầu tại giá và số dư quan sát. Lượng bán được tính để tăng dần cú sốc qua các giờ đầu. Hoạt động arbitrage base được mô phỏng với cùng seed và cấu hình, không có cú sốc."]
        return "\n".join(lines) + "\n"

    def artifacts(self, include_trajectories=True):
        yield "sessions.csv", self.sessions.to_csv(index=False)
        yield "summary.csv", self.summary.to_csv(index=False)
        yield "manifest.json", json_text(self.metadata)
        yield "report.md", self.report()
        if not self.observed_baseline.empty:
            yield "base_observed.csv", self.observed_baseline.to_csv(index=False)
        if include_trajectories:
            for result in [*self.results, *self.baseline_results]:
                folder = result.metadata["study_run_id"]
                yield f"{folder}/hourly.csv", result.hourly.to_csv(index=False)
                yield f"{folder}/transactions.csv", result.transactions.to_csv(index=False)
                yield f"{folder}/metadata.json", json_text(result.metadata)

    def export(self, directory, include_trajectories=True):
        for name, body in self.artifacts(include_trajectories):
            path = Path(directory) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")

    def archive(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
            for name, body in self.artifacts():
                out.writestr(name, body)
        return buffer.getvalue()


def study(dataset, cfg, scenarios, repetitions=3, progress=None):
    cfg = study_config(dataset, cfg)
    if type(repetitions) is not int or not 3 <= repetitions <= 30:
        raise ValueError("Use 3–30 seeds to calculate a recovery average")
    if not scenarios or len({s.name for s in scenarios}) != len(scenarios):
        raise ValueError("Select distinct scenarios")
    if len({s.token for s in scenarios}) != 1:
        raise ValueError("Use one target coin per study")
    results, records, baseline_results = [], [], []
    compare = any(case.shock_pool_price is not None for case in scenarios)
    total = (len(scenarios) + compare) * repetitions
    for index, case in enumerate(scenarios):
        for seed in range(cfg.seed, cfg.seed + repetitions):
            result = run(dataset, replace(cfg, seed=seed), case)
            run_id = f"s{index:02d}_seed{seed}"
            result.metadata["study_run_id"] = run_id
            records.extend(dict(row, run_id=run_id, confidence_enabled=cfg.enable_confidence,
                                external_market_enabled=cfg.enable_external_market) for row in result.metadata["coin_metrics"])
            results.append(result)
            if progress:
                progress(len(results), total, f"{scenario_label(case.name)} / seed {seed}")
    sessions = pd.DataFrame(records)
    used = dataset.states.ts_utc.iloc[:HORIZON + 1]
    observed = pd.DataFrame()
    if compare:
        observed = dataset.states.iloc[:HORIZON + 1][["ts_utc", *[f"bal_{t}" for t in TOKENS]]].reset_index(drop=True).copy()
        observed["elapsed_hours"] = range(HORIZON + 1)
        market = dataset.market(used)
        flows = dataset.flows.set_index("ts_utc").reindex(used.iloc[:-1])
        for coin in TOKENS:
            observed[f"historical_{coin}"] = market[coin].to_numpy()
        for action in ("add", "remove"):
            amounts = flows.reindex(columns=[f"lp_{action}_amount_{t}" for t in TOKENS])
            values = amounts.to_numpy() * market.iloc[:-1].to_numpy()
            observed[f"lp_{action}_usd"] = [float("nan"), *pd.Series(values.sum(axis=1)).where(
                flows["origin_lp"].isin(["observed", "observed_api"]).to_numpy())]
        for seed in range(cfg.seed, cfg.seed + repetitions):
            result = run(dataset, replace(cfg, seed=seed), Scenario(token=scenarios[0].token))
            result.metadata["study_run_id"] = f"base_seed{seed}"
            baseline_results.append(result)
            if progress:
                progress(len(results) + len(baseline_results), total, f"Base không sốc / seed {seed}")
    inputs = [dataset.states.iloc[:HORIZON + 1], dataset.prices.loc[dataset.prices.ts_utc.isin(used)].sort_values(["ts_utc", "token"]),
              dataset.gas.loc[dataset.gas.ts_utc.isin(used)].sort_values("ts_utc"),
              dataset.flows.loc[dataset.flows.ts_utc < used.iloc[-1]].sort_values("ts_utc")]
    code = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")) + [cfg.data_dir / "abm_data/stableswap.py"]:
        code.update(path.name.encode() + path.read_bytes())
    metadata = dict(protocol=PROTOCOL, config=asdict(cfg), scenarios=[asdict(s) for s in scenarios],
        scenario_parameters_status="ESTIMATED", confidence_status="EXTERNAL_DISCOUNT_MEMORY" if cfg.enable_confidence else "DISABLED",
        seeds=list(range(cfg.seed, cfg.seed + repetitions)), repetitions=repetitions, points=HORIZON+1, intervals=HORIZON,
        data_window=dict(start=str(used.iloc[0]), end=str(used.iloc[-1])),
        input_sha256=hashlib.sha256("\n".join(f.to_csv(index=False) for f in inputs).encode()).hexdigest(),
        code_sha256=code.hexdigest())
    metadata["study_id"] = "scenario_" + hashlib.sha256(json_text(metadata).encode()).hexdigest()[:16]
    return Study(results, sessions, aggregate_sessions(sessions), metadata, baseline_results, observed)


def mode_label(config):
    return (f"Niềm tin: {'bật' if config['enable_confidence'] else 'tắt'} · "
            f"Thị trường ngoài: {'hạn chế' if config['enable_external_market'] else 'lý tưởng'}")


