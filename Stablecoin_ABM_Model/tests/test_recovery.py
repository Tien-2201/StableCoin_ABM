import io
import json
import zipfile
import unittest
from dataclasses import asdict, replace
import numpy as np
import pandas as pd
from abm.config import load_config
from abm.data import load_data
from abm.scenarios import Scenario
from abm.simulation import run
from abm.recovery import study, study_config, PROTOCOL
from abm.recovery_metrics import price_episode, aggregate_sessions
from abm.plots import price_comparison


class PegDefinitionTests(unittest.TestCase):
    def test_confirmation_requires_full_hours(self):
        self.assertFalse(price_episode([.95] + [1.] * 6, range(7))["recovered"])
        self.assertEqual(price_episode([.95] + [1.] * 7, range(8))["recovery_hours"], 1)

    def test_unrecovered_not_zero_and_exactly_240_intervals(self):
        m = price_episode([.95] * 241, range(241))
        self.assertEqual(m["hours_outside_peg"], 240)
        self.assertTrue(m["recovery_censored"])
        self.assertIsNone(m["recovery_hours"])

    def test_no_depeg_is_not_recovery(self):
        m = price_episode([1.] * 241, range(241))
        self.assertFalse(m["eligible"])
        self.assertFalse(m["recovered"])

    def test_late_relapse_is_failure(self):
        m = price_episode([.95] + [1.] * 7 + [1.05, 1.], range(10))
        self.assertFalse(m["recovered"])
        self.assertTrue(m["relapsed_after_first_recovery"])

    def test_average_uses_successful_runs_not_zero_for_failure_or_no_event(self):
        sequences = [[1.] * 241, [.95] * 4 + [1.] * 237, [.95] * 241]
        rows = [dict(price_episode(p, range(241)), scenario="test", coin="USDC", is_target=True) for p in sequences]
        row = aggregate_sessions(pd.DataFrame(rows)).iloc[0]
        self.assertEqual(row.eligible_sessions, 2)
        self.assertEqual(row.recovered_sessions, 1)
        self.assertEqual(row.mean_recovery_hours, 4.)
        self.assertEqual(row.success_rate, .5)


class ScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = replace(load_config(), holders=12, lps=4, arbitrageurs=2)
        cls.data = load_data(cls.cfg)
        cls.case = Scenario("case", sell_ratio=.2, lp_run=.4)
        cls.study = study(cls.data, cls.cfg, [cls.case], 3)

    def test_exact_requested_scenario_and_only_repeated_seeds(self):
        self.assertEqual(len(self.study.results), 3)
        self.assertEqual(self.study.metadata["scenarios"], [asdict(self.case)])
        self.assertEqual([r.metadata["config"]["seed"] for r in self.study.results], [42, 43, 44])
        for r in self.study.results:
            self.assertEqual(r.metadata["scenario"], asdict(self.case))
        self.assertNotIn("decisions", self.study.metadata)
        self.assertEqual(len(self.study.sessions), 9)

    def test_240_hours_real_timestamps_and_conservation(self):
        times = pd.DatetimeIndex(self.data.states.ts_utc.iloc[:241])
        market = self.data.market(times)
        for r in self.study.results:
            self.assertEqual(r.hourly.elapsed_hours.tolist(), list(range(241)))
            self.assertTrue(pd.DatetimeIndex(r.hourly.ts_utc).equals(times))
            for coin in ("DAI", "USDC", "USDT"):
                np.testing.assert_array_equal(r.hourly[f"historical_{coin}"], market[coin])
            self.assertLess(r.hourly.token_accounting_error.max(), 1e-5)

    def test_no_tuning_and_reproducible(self):
        direct = run(self.data, self.cfg, self.case)
        pd.testing.assert_frame_equal(self.study.results[0].hourly, direct.hourly)
        again = study(self.data, self.cfg, [self.case], 3)
        pd.testing.assert_frame_equal(self.study.summary, again.summary)
        self.assertEqual(self.study.metadata["study_id"], again.metadata["study_id"])

    def test_missing_timestamp_rejected_and_no_future_calibration(self):
        with self.assertRaisesRegex(ValueError, "241"):
            study_config(replace(self.data, states=self.data.states.drop(index=10)), self.cfg)
        altered = replace(self.data, prices=self.data.prices.copy())
        altered.prices.loc[altered.prices.ts_utc > self.data.states.ts_utc.iloc[240], "price_usd"] *= 2
        pd.testing.assert_frame_equal(run(altered, self.cfg, self.case).hourly, self.study.results[0].hourly)

    def test_original_695_hours_preserved_and_price_comparison_uses_all_seeds(self):
        self.assertEqual(len(self.data.states), 696)
        self.assertEqual(len(self.data.flows.loc[self.data.flows.ts_utc < self.data.states.ts_utc.max()]), 695)
        self.assertIn("lp_add_amount_DAI", self.data.flows)
        comparison = price_comparison(self.study.results)
        self.assertEqual(len(comparison), 241 * 3 * 2)
        self.assertEqual(set(comparison.Coin), {"DAI", "USDC", "USDT"})
        for coin in ("DAI", "USDC", "USDT"):
            curve = comparison.loc[(comparison.Coin == coin) & (comparison["Đường giá"] == "Mô phỏng · kịch bản")]
            expected = np.mean([r.hourly[f"pool_price_{coin}"].to_numpy() for r in self.study.results], axis=0)
            np.testing.assert_allclose(curve["Giá (USD)"], expected)

    def test_export_simple_report_and_seed_manifest(self):
        with zipfile.ZipFile(io.BytesIO(self.study.archive())) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["protocol"], PROTOCOL)
            self.assertEqual(manifest["seeds"], [42, 43, 44])
            self.assertEqual(len(manifest["input_sha256"]), 64)
            self.assertNotIn("effects.csv", archive.namelist())
            self.assertFalse(any(p.startswith("control_") for p in archive.namelist()))
            self.assertEqual(archive.testzip(), None)
        self.assertEqual(len(self.study.conclusion("case")), 3)

    def test_single_seed_rejected(self):
        with self.assertRaisesRegex(ValueError, "3–30"):
            study(self.data, self.cfg, [self.case], 1)


if __name__ == "__main__":
    unittest.main()
