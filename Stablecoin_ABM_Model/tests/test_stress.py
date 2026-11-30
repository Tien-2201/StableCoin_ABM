import unittest
from dataclasses import replace
import numpy as np
import pandas as pd
from abm.config import load_config
from abm.data import load_data
from abm.scenarios import Scenario, presets
from abm.confidence import assessed_peg_risk, confidence_components, update_confidence
from abm.external_market import ExternalMarket
from abm.agents import Holder, LiquidityProvider, Arbitrageur
from abm.stable_swap import Pool, original_formula
from abm.recovery_shock import initial_sell_shock
from abm.simulation import run


class StressMechanismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config()
        cls.data = load_data(cls.cfg)

    def pool(self):
        return Pool([1e6] * 3, 4000, .00015, original_formula(self.cfg.data_dir))

    def test_confidence_has_symmetric_bounded_memory(self):
        neutral = np.ones(3)
        stressed = np.array([1., .8, 1.])
        c = neutral
        for _ in range(6):
            c = update_confidence(c, stressed, 6)
        np.testing.assert_allclose(c, [1., .9, 1.])
        for _ in range(6):
            c = update_confidence(c, neutral, 6)
        np.testing.assert_allclose(c, [1., .95, 1.])
        self.assertTrue(((c >= 0) & (c <= 1)).all())

    def test_pool_and_execution_stress_are_diagnostics_not_additional_trust_penalties(self):
        initial = np.ones(3)*1e6
        balances = np.array([.6, 1.2, .6])*1e6
        signals = confidence_components(np.array([1., .8, 1.]), balances, initial, np.ones(3), self.cfg,
                                        access=.5, delay=12, historical=np.ones(3), reference=np.ones(3))
        np.testing.assert_array_equal(signals["target"], np.ones(3))
        self.assertGreater(signals["liquidity"], 0)
        self.assertGreater(signals["inventory"][1], 0)
        self.assertGreater(signals["peg"][1], 0)
        self.assertGreater(signals["external"], 0)
        np.testing.assert_allclose(assessed_peg_risk(np.array([.09, .02]), np.array([.95, .94])), [.09, .06])

    def test_initial_confidence_is_identical_for_every_severity_and_signals_are_auditable(self):
        cfg = replace(self.cfg, holders=12, lps=4, arbitrageurs=2, steps=12)
        for case in presets().values():
            h = run(self.data, cfg, case).hourly
            for coin in ("DAI", "USDC", "USDT"):
                self.assertEqual(h[f"pool_price_{coin}"].iloc[0], h[f"historical_{coin}"].iloc[0])
                self.assertEqual(h[f"balance_{coin}"].iloc[0], self.data.states[f"bal_{coin}"].iloc[0])
            self.assertEqual(h.lp_withdrawal_usd.iloc[0], 0)
            self.assertTrue((h.pool_price_USDC.iloc[:case.ramp_hours + 1].diff().dropna() < 0).all())
            # The ramp applies additional sells only. Agents can push the
            # price below the target before the final sell is considered.
            peak_price = h.pool_price_USDC.iloc[case.ramp_hours]
            self.assertLessEqual(peak_price, case.shock_pool_price + 1e-6)
            self.assertGreater(peak_price, case.shock_pool_price - .01)
            np.testing.assert_array_equal(h[[f"confidence_{c}" for c in ("DAI", "USDC", "USDT")]].iloc[0], np.ones(3))
            for c in ("DAI", "USDC", "USDT"):
                expected = h[f"market_{c}"] / h[f"historical_{c}"]
                np.testing.assert_allclose(h[f"confidence_target_{c}"], np.clip(expected, 0, 1), atol=1e-12)
            self.assertTrue((h.filter(regex="^confidence_target_").to_numpy() <= 1).all())

    def test_confidence_changes_holder_and_lp_decisions_without_forcing_price(self):
        p = self.pool()
        h = Holder(np.array([0., 10000., 0.]), 8.)
        total = p.balances + h.wallet
        e = h.act(p, np.ones(3), np.ones(3), np.random.default_rng(2),
                  dict(holder_activity=1., order_size_tokens=1000.), self.cfg, Scenario(), 0, np.array([1., .2, 1.]))
        self.assertEqual(e["i"], 1)
        self.assertNotEqual(e["j"], 1)
        np.testing.assert_allclose(total, p.balances + h.wallet)
        p = self.pool()
        lp = LiquidityProvider(np.zeros(3), p.supply * .1, .001)
        self.assertIsNone(lp.act(p, np.ones(3), np.random.default_rng(2), dict(hourly_fee_yield=0), self.cfg, 0., 0., np.ones(3)))
        action = lp.act(p, np.ones(3), np.random.default_rng(2), dict(hourly_fee_yield=0), self.cfg, 0., 0., np.array([1., .2, 1.]))
        self.assertEqual(action[0], "lp_withdraw")

    def test_shared_external_capacity_and_cost_increase(self):
        market = ExternalMarket(np.ones(3), 1000., 20.)
        first = market.quote(0, 1, 100., 100.)
        market.execute(first)
        second = market.quote(0, 1, 100., 100.)
        self.assertGreater(second["impact_cost"], first["impact_cost"])
        market.execute(second)
        self.assertIsNone(market.quote(0, 1, 400., 400.))
        self.assertIsNone(ExternalMarket(np.ones(3), 0., 20.).quote(0, 1, 1., 1.))

    def test_settlement_locks_cash_and_preserves_equity(self):
        prices = np.array([1., .97, 1.])
        arb = Arbitrageur(100000.)
        e = arb.act(self.pool(), prices, 1., 1., ExternalMarket(prices, 100000., 20.), hour=1, settlement_hours=12)
        self.assertIsNotNone(e)
        self.assertLess(arb.cash_usd, 100000.)
        self.assertGreater(arb.pending_usd, 0.)
        self.assertAlmostEqual(arb.cash_usd + arb.pending_usd, 100000. + e["profit_usd"])
        self.assertEqual(arb.settle(12), 0.)
        self.assertGreater(arb.settle(13), 0.)
        self.assertAlmostEqual(arb.cash_usd, 100000. + e["profit_usd"])
        self.assertEqual(arb.pending_usd, 0.)

    def test_shock_uses_exact_budget_and_routes_adaptively(self):
        p = Pool([10000., 1e6, 1e6], 4000, .00015, original_formula(self.cfg.data_dir))
        e = initial_sell_shock(p, np.ones(3), 1, 500000.)
        self.assertAlmostEqual(sum(t["input_usd"] for t in e), 500000.)
        self.assertGreater(sum(t["dy"] for t in e if t["j"] == 2), sum(t["dy"] for t in e if t["j"] == 0))
        self.assertTrue((p.balances > 0).all())

    def test_full_run_conserves_tokens_cash_and_preserves_real_prices(self):
        cfg = replace(self.cfg, holders=12, lps=4, arbitrageurs=2, steps=120)
        r = run(self.data, cfg, presets()["severe"])
        h = r.hourly
        self.assertLess(h.token_accounting_error.max(), 1e-5)
        self.assertLess(h.arb_capital_accounting_error.max(), 1e-6)
        self.assertTrue((h.external_turnover_usd <= h.external_capacity_usd + 1e-6).all())
        self.assertGreater(h.arb_pending_usd.max(), 0)
        for coin in ("DAI", "USDC", "USDT"):
            np.testing.assert_array_equal(h[f"historical_{coin}"], self.data.market(pd.DatetimeIndex(h.ts_utc))[coin])
        self.assertTrue(h.confidence_USDC.between(0, 1).all())

    def test_exactly_three_physical_severities_share_confidence_rule(self):
        levels = list(presets().values())
        self.assertEqual(list(presets()), ["mild", "moderate", "severe"])
        for field in ("sell_ratio", "lp_run", "duration", "settlement_hours"):
            values = [getattr(s, field) for s in levels]
            self.assertEqual(values, sorted(values))
        self.assertGreater(levels[0].external_access, levels[1].external_access)
        self.assertGreater(levels[1].external_access, levels[2].external_access)
        self.assertNotIn("confidence_loss", Scenario.__dataclass_fields__)
        self.assertEqual(self.cfg.confidence_half_life_hours, 6.)

    def test_longer_adverse_news_has_no_effect_before_the_timelines_diverge(self):
        cfg = replace(self.cfg, holders=12, lps=4, arbitrageurs=2, steps=36)
        case = Scenario(sell_ratio=.2, market_discount=.03, external_access=.1, settlement_hours=8, duration=12)
        short = run(self.data, cfg, case)
        long = run(self.data, cfg, replace(case, duration=72))
        pd.testing.assert_frame_equal(short.hourly.iloc[:13], long.hourly.iloc[:13])
        self.assertNotEqual(long.hourly.confidence_USDC.iloc[24], short.hourly.confidence_USDC.iloc[24])

    def test_settlement_can_remain_pending_at_horizon_and_zero_access_blocks_arbitrage(self):
        cfg = replace(self.cfg, holders=12, lps=4, arbitrageurs=2, steps=2)
        case = Scenario(sell_ratio=.4, external_access=.1, settlement_hours=12)
        result = run(self.data, cfg, case)
        self.assertGreater(result.hourly.arb_pending_usd.iloc[-1], 0.)
        blocked = run(self.data, cfg, replace(case, external_access=0.))
        self.assertEqual(blocked.hourly.arbitrage_trades.sum(), 0)
        self.assertEqual(blocked.hourly.arb_pending_usd.max(), 0.)

    def test_invalid_parameters_rejected(self):
        for kwargs in (dict(external_access=-.1), dict(settlement_hours=-1), dict(sell_ratio=1.)):
            with self.assertRaises(ValueError): Scenario(**kwargs)

        with self.assertRaises(ValueError):
            replace(self.cfg, confidence_half_life_hours=0)

    def test_disabled_mechanisms_remove_all_related_effects(self):
        cfg = replace(self.cfg, holders=12, lps=4, arbitrageurs=2, steps=48,
                      enable_confidence=False, enable_external_market=False)
        case = presets()["severe"]
        off = run(self.data, cfg, case)
        neutral = run(self.data, cfg, replace(case, external_access=1., settlement_hours=0))
        cols = [c for c in off.hourly if not c.startswith(("confidence_target_", "confidence_peg_stress_", "confidence_inventory_stress_", "confidence_external_stress"))]
        pd.testing.assert_frame_equal(off.hourly[cols], neutral.hourly[cols])
        np.testing.assert_array_equal(off.hourly[[f"confidence_{c}" for c in ("DAI", "USDC", "USDT")]], np.ones((49, 3)))
        self.assertEqual(off.hourly.arb_pending_usd.max(), 0.)
        self.assertEqual(off.hourly.external_impact_cost_usd.sum(), 0.)
        self.assertFalse(off.hourly.external_market_enabled.any())

    def test_switches_are_independent(self):
        cfg = replace(self.cfg, holders=12, lps=4, arbitrageurs=2, steps=48)
        case = presets()["severe"]
        beliefs_only = run(self.data, replace(cfg, enable_external_market=False), case)
        self.assertLess(beliefs_only.hourly.confidence_USDC.min(), 1.)
        self.assertEqual(beliefs_only.hourly.arb_pending_usd.max(), 0.)
        market_only = run(self.data, replace(cfg, enable_confidence=False), case)
        np.testing.assert_array_equal(market_only.hourly[[f"confidence_{c}" for c in ("DAI", "USDC", "USDT")]], np.ones((49, 3)))
        self.assertGreater(market_only.hourly.arb_pending_usd.max(), 0.)
        self.assertTrue((market_only.hourly.external_turnover_usd <= market_only.hourly.external_capacity_usd + 1e-6).all())

    def test_extending_to_240_hours_keeps_the_first_120_hours_unchanged(self):
        cfg = replace(self.cfg, holders=12, lps=4, arbitrageurs=2)
        case = presets()["severe"]
        short = run(self.data, replace(cfg, steps=120), case)
        long = run(self.data, replace(cfg, steps=240), case)
        self.assertEqual(len(long.hourly), 241)
        pd.testing.assert_frame_equal(short.hourly, long.hourly.iloc[:121])
        self.assertFalse(long.hourly.support_active.iloc[case.duration])
        self.assertTrue(long.hourly.support_active.iloc[case.duration + 1])
        for hour, discount in ((0, 0.), (case.ramp_hours, case.market_discount),
                               (case.duration + 8, case.market_discount / 2)):
            row = long.hourly.iloc[hour]
            self.assertAlmostEqual(row.market_USDC / row.historical_USDC, 1 - discount)
            self.assertAlmostEqual(row.market_DAI / row.historical_DAI, 1 - discount * case.dai_spillover)
            self.assertEqual(row.market_USDT, row.historical_USDT)
        self.assertLess(long.hourly.token_accounting_error.max(), 1e-5)


if __name__ == "__main__":
    unittest.main()
