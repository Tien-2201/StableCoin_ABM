import argparse
from dataclasses import replace
from .config import load_config
from .data import load_data, refresh_prices
from .scenarios import presets
from .recovery import study, HORIZON


def main():
    parser = argparse.ArgumentParser(description="Run fixed scenarios for 240 hours")
    parser.add_argument("--config")
    parser.add_argument("--steps", type=int, choices=[HORIZON], default=HORIZON, help="Fixed horizon: 240 hours")
    parser.add_argument("--confidence", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--external-market", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--scenarios", nargs="+", choices=list(presets()), default=["moderate"])
    parser.add_argument("--target", choices=["DAI", "USDC", "USDT"], default="USDC")
    parser.add_argument("--refresh-prices", action="store_true")
    args = parser.parse_args()
    cfg = load_config(args.config)
    if args.seed is not None:
        cfg = replace(cfg, seed=args.seed)
    if args.confidence is not None:
        cfg = replace(cfg, enable_confidence=args.confidence)
    if args.external_market is not None:
        cfg = replace(cfg, enable_external_market=args.external_market)
    dataset = load_data(cfg)
    if args.refresh_prices:
        print("\n".join(refresh_prices(cfg, dataset)))
    cases = [replace(presets()[name], token=["DAI", "USDC", "USDT"].index(args.target)) for name in args.scenarios]
    def progress(done, total, label):
        print(f"[{done}/{total}] {label}", flush=True)
    result = study(dataset, cfg, cases, args.repetitions, progress=progress)
    directory = cfg.runtime_dir / "scenarios" / result.metadata["study_id"]
    result.export(directory)
    print(result.report())
    print(f"Results: {directory}")


if __name__ == "__main__":
    main()
