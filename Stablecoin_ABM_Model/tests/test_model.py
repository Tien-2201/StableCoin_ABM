"""Synthetic fixtures test identities; integration tests use sibling data read-only."""
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from abm.config import load_config, Config
from abm.stable_swap import Pool, original_formula
from abm.cache import normalize, merge_prices, atomic_csv, temporary_workspace
from abm.data import load_data, calibrate, refresh_prices
from abm.agents import Holder, LiquidityProvider, Arbitrageur
from abm.external_market import ExternalMarket
from abm.scenarios import Scenario, presets
from abm.simulation import run

CFG = load_config()
CFG.runtime_dir.mkdir(parents=True, exist_ok=True)


class FormulaTests(unittest.TestCase):
    def setUp(self):
        self.formula = original_formula(CFG.data_dir)
        self.pool = Pool([1e6] * 3, 4000, 0.00015, self.formula)

    def test_balanced_invariant_and_mid(self):
        self.assertAlmostEqual(self.pool.invariant(), 3e6, places=6)
        self.assertAlmostEqual(self.pool.mid(0, 1), 1, places=7)

    def test_fee_output_and_invariant_growth(self):
        p = self.pool
        d = p.invariant()
        gross = p.quote(0, 1, 10000, fee=False)
        net = p.quote(0, 1, 10000)
        self.assertAlmostEqual(net / gross, 1 - p.fee)
        dy, slip, fee = p.swap(0, 1, 10000)
        self.assertGreater(p.invariant(), d)
        self.assertGreater(slip, 1.5)
        self.assertAlmostEqual(fee, gross - net)
        self.assertAlmostEqual(p.balances[1], 1e6 - dy)

    def test_no_fee_invariant_and_round_trip(self):
        p = Pool([1e6] * 3, 4000, 0, self.formula)
        invariant = p.invariant()
        out, _, _ = p.swap(0, 1, 50000)
        back, _, _ = p.swap(1, 0, out)
        self.assertAlmostEqual(p.invariant(), invariant, delta=1e-6)
        self.assertAlmostEqual(back, 50000, delta=1e-6)
        p = self.pool
        out, _, _ = p.swap(0, 1, 50000)
        back, _, _ = p.swap(1, 0, out)
        self.assertLess(back, 50000)

    def test_slippage_grows_with_size(self):
        p = self.pool
        small = p.quote(0, 1, 1000) / 1000
        large = p.quote(0, 1, 500000) / 500000
        self.assertGreater(small, large)

    def test_lp_mint_burn_value(self):
        p = self.pool
        supply, invariant = p.supply, p.invariant()
        minted = p.deposit(p.balances * 0.1)
        self.assertAlmostEqual(minted / supply, 0.1)
        self.assertAlmostEqual(p.invariant() / invariant, 1.1)
        amount = p.withdraw(minted)
        np.testing.assert_allclose(amount, [1e5] * 3)
        np.testing.assert_allclose(p.balances, [1e6] * 3)

    def test_reject_invalid_actions(self):
        for args in ((0, 0, 10), (0, 1, -1), (0, 1, float("nan"))):
            with self.assertRaises(ValueError):
                self.pool.quote(*args)
        with self.assertRaises(ValueError):
            self.pool.withdraw(self.pool.supply)
        with self.assertRaises(ValueError):
            self.pool.deposit([100, 0, 0])

    def test_original_formula_onchain_validation(self):
        # The supplied validation table is real, precomputed on-chain get_dy evidence.
        root = CFG.data_dir / "data" / "abm30"
        validation = pd.read_csv(root / "formula_validation_3pool.csv")
        errors = validation["err_bps_x1.0"].dropna().abs()
        self.assertGreater(len(errors), 0)
        self.assertLess(errors.max(), 10)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.cached = pd.DataFrame(dict(ts_utc=[1793433600, 1793437200], token=["USDC"] * 2,
                                        price_usd=[1.0, 0.99], origin=["observed"] * 2, status=["CACHED"] * 2))

    def test_partial_api_union_and_precedence(self):
        new = pd.DataFrame(dict(ts_utc=["2026-10-31T08:00:00Z"], token=["USDC"], price_usd=[0.98], origin=["observed_api"]))
        merged = merge_prices(self.cached, new)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged.price_usd.iloc[0], 0.98)
        self.assertEqual(merged.status.tolist(), ["REAL", "CACHED"])

    def test_invalid_api_preserves_cache(self):
        invalid = self.cached.assign(price_usd=[float("nan"), -1])
        merged = merge_prices(self.cached, invalid)
        self.assertEqual(merged.price_usd.tolist(), [1.0, 0.99])

    def test_timestamp_deduplication(self):
        both = pd.concat([self.cached, self.cached])
        clean = normalize(both, ["ts_utc", "token"], ["price_usd"])
        self.assertEqual(len(clean), 2)
        self.assertEqual(str(clean.ts_utc.dt.tz), "UTC")

    def test_atomic_cache_roundtrip(self):
        with temporary_workspace(CFG.runtime_dir) as temp:
            path = Path(temp) / "cache.csv"
            atomic_csv(self.cached, path)
            self.assertEqual(len(pd.read_csv(path)), 2)
            self.assertEqual(len(list(Path(temp).glob("*.tmp"))), 0)

    def test_api_import_failure_falls_back_without_mutating_source(self):
        data = load_data(CFG)
        with temporary_workspace(CFG.runtime_dir) as temp:
            cfg = replace(CFG, runtime_dir=Path(temp))
            original = __import__
            def import_error(name, *args, **kwargs):
                if name == "abm_data.collect":
                    raise ImportError("deliberate test outage")
                return original(name, *args, **kwargs)
            with patch("builtins.__import__", side_effect=import_error):
                notes = refresh_prices(cfg, data)
            self.assertTrue(any("failed" in s for s in notes))
            self.assertEqual(len(data.prices), 696 * 3)
            self.assertFalse((Path(temp) / "cache/prices.csv").exists())


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.pool = Pool([1e6] * 3, 4000, 0.00015, original_formula(CFG.data_dir))

    def test_holder_flees_depegged_token_and_conserves_tokens(self):
        holder = Holder(np.array([0., 100000., 0.]), 8)
        total = holder.wallet + self.pool.balances
        e = holder.act(self.pool, np.array([1., 0.9, 1.]), np.ones(3), np.random.default_rng(2),
                       dict(holder_activity=1, order_size_tokens=1000), CFG, Scenario(), 0)
        self.assertEqual(e["i"], 1)
        self.assertGreater(e["dx"], 0)
        np.testing.assert_allclose(total, holder.wallet + self.pool.balances)
        self.assertTrue((holder.wallet >= 0).all())

    def test_lp_risk_withdraws_and_fee_return_deposits(self):
        lp = LiquidityProvider(np.array([10000.] * 3), self.pool.supply * 0.1, 0.001)
        total = lp.wallet + self.pool.balances
        decision = lp.act(self.pool, np.array([1., 0.9, 1.]), np.random.default_rng(1),
                          dict(hourly_fee_yield=0), CFG, 0, 0)
        self.assertEqual(decision[0], "lp_withdraw")
        np.testing.assert_allclose(total, lp.wallet + self.pool.balances)
        decision = lp.act(self.pool, np.ones(3), np.random.default_rng(3),
                          dict(hourly_fee_yield=0.01), CFG, 0, 0.01)
        self.assertEqual(decision[0], "lp_deposit")
        np.testing.assert_allclose(total, lp.wallet + self.pool.balances)

    def test_arbitrage_requires_profit_after_gas(self):
        arb = Arbitrageur(100000)
        self.assertIsNone(arb.act(self.pool, np.ones(3), 1, 1))
        before = arb.cash_usd
        event = arb.act(self.pool, np.array([1, 0.97, 1]), 1, 1)
        self.assertGreater(event["profit_usd"], 0)
        self.assertGreater(arb.cash_usd, before)
        self.assertEqual(event["i"], 1)
        self.assertIsNone(arb.act(self.pool, np.array([1, 0.97, 1]), 1e9, 1))
        self.assertIsNone(arb.act(self.pool, np.array([1, 0.97, 1]), 1, 0))

    def test_arbitrage_can_replenish_nearly_exhausted_input_coin(self):
        pool = Pool([0.15, 300000, 110000], 4000, 0.00015, original_formula(CFG.data_dir))
        arb = Arbitrageur(100000)
        # Isolate replenishment logic with adequate external turnover capacity.
        event = arb.act(pool, np.ones(3), 1, 1, ExternalMarket(np.ones(3), 1e6, 20.))
        self.assertIsNotNone(event)
        self.assertEqual(event["i"], 0)
        self.assertGreater(event["dx"], 0.15)
        self.assertGreater(event["profit_usd"], 0)


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data(CFG)
        cls.cfg = replace(CFG, steps=36, holders=20, lps=5, arbitrageurs=2)

    def test_reproducibility_and_finite_states(self):
        a = run(self.data, self.cfg, Scenario())
        b = run(self.data, self.cfg, Scenario())
        pd.testing.assert_frame_equal(a.hourly, b.hourly)
        self.assertTrue(np.isfinite(a.hourly.select_dtypes("number")).all().all())
        self.assertLess(a.hourly.token_accounting_error.max(), 1e-5)
        self.assertTrue((a.hourly.filter(regex="^balance_") > 0).all().all())

    def test_hourly_grid_accepts_all_timestamp_resolutions(self):
        cfg = replace(self.cfg, steps=2)
        reference = None
        for unit in ("s", "ms", "us", "ns"):
            with self.subTest(unit=unit):
                states = self.data.states.copy()
                states["ts_utc"] = states.ts_utc.dt.as_unit(unit)
                result = run(replace(self.data, states=states), cfg, Scenario())
                values = result.hourly.select_dtypes("number")
                if reference is None:
                    reference = values
                else:
                    pd.testing.assert_frame_equal(reference, values)

    def test_non_hourly_state_grid_is_rejected(self):
        states = self.data.states.copy()
        states.loc[1, "ts_utc"] += pd.Timedelta(minutes=1)
        with self.assertRaisesRegex(ValueError, "Non-contiguous"):
            run(replace(self.data, states=states), self.cfg, Scenario())

    def test_initial_stress_changes_pool_not_real_external_prices(self):
        baseline = run(self.data, self.cfg, Scenario())
        stress = run(self.data, self.cfg, Scenario("stress", sell_ratio=0.2, lp_run=0.4))
        self.assertAlmostEqual(stress.metadata["initial_sell_executed_usd"], stress.metadata["initial_sell_budget_usd"], delta=1e-6)
        self.assertFalse(np.allclose(stress.hourly.filter(regex="^balance_").iloc[0], baseline.hourly.filter(regex="^balance_").iloc[0]))
        self.assertGreater(stress.hourly.lp_withdrawal_usd.sum(), 0)
        self.assertLess(stress.hourly.token_accounting_error.max(), 1e-5)
        np.testing.assert_array_equal(baseline.hourly.market_USDC, stress.hourly.market_USDC)

    def test_no_future_data_in_calibration(self):
        altered = replace(self.data, flows=self.data.flows.copy())
        cols = [c for c in altered.flows if c.startswith("vol_sold_")]
        altered.flows[cols] *= 100
        self.assertEqual(calibrate(self.data, self.cfg), calibrate(altered, self.cfg))

    def test_missing_price_fails_explicitly(self):
        bad = replace(self.data, prices=self.data.prices.loc[~((self.data.prices.token == "USDC") &
            (self.data.prices.ts_utc == self.data.states.iloc[0].ts_utc))])
        with self.assertRaisesRegex(ValueError, "Missing market"):
            run(bad, self.cfg, Scenario())

    def test_all_scenario_types_execute(self):
        cfg = replace(self.cfg, steps=10)
        for name, scenario in presets().items():
            with self.subTest(scenario=name):
                result = run(self.data, cfg, scenario)
                self.assertEqual(len(result.hourly), 11)
                self.assertLess(result.hourly.token_accounting_error.max(), 1e-5)

    def test_config_protects_source_and_bad_window(self):
        with self.assertRaises(ValueError):
            replace(CFG, runtime_dir=CFG.data_dir / "cache")
        with self.assertRaises(ValueError):
            replace(CFG, risk_aversion=float("nan"))
        with self.assertRaises(ValueError):
            run(self.data, replace(self.cfg, steps=len(self.data.states)), Scenario())


if __name__ == "__main__":
    unittest.main()
