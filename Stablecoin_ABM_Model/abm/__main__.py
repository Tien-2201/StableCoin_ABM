import argparse
from dataclasses import replace
from .config import load_config
from .data import load_data, refresh_prices
from .scenarios import presets
from .simulation import experiment
from .cache import atomic_csv


def main():
    parser = argparse.ArgumentParser(description="Historical-data-based Curve 3pool ABM")
    parser.add_argument("--config")
    parser.add_argument("--steps", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--scenarios", nargs="+", choices=list(presets()), default=["baseline", "combined"])
    parser.add_argument("--refresh-prices", action="store_true")
    args = parser.parse_args()
    cfg = load_config(args.config)
    cfg = replace(cfg, **{key: getattr(args, key) for key in ("steps", "seed") if getattr(args, key) is not None})
    dataset = load_data(cfg)
    if args.refresh_prices:
        print("\n".join(refresh_prices(cfg, dataset)))
    results, summary = experiment(dataset, cfg, [presets()[name] for name in args.scenarios], args.repetitions)
    for result in results:
        result.export(cfg.runtime_dir / "results" / f"{result.metadata['scenario']['name']}_{result.metadata['config']['seed']}")
    atomic_csv(summary, cfg.runtime_dir / "results" / "comparison.csv")
    print(summary.to_string(index=False))
    print(f"Results: {cfg.runtime_dir / 'results'}")


if __name__ == "__main__":
    main()
