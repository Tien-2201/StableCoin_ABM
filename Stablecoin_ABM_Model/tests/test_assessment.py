import unittest
from dataclasses import replace
from abm.config import load_config
from abm.data import load_data
from abm.scenarios import Scenario, presets
from abm.simulation import experiment
from abm.assessment import assess, assessment_markdown
from abm.ui import line_chart, summary_display


class AssessmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = replace(load_config(), steps=18, holders=20, lps=5, arbitrageurs=2)
        cls.results, cls.summary = experiment(load_data(cls.cfg), cls.cfg,
            [Scenario(), Scenario("lp_run_50pct", shock_step=3, duration=3, lp_run=0.5)], 2)

    def test_report_tracks_actual_numbers_and_paired_seed(self):
        stress = self.results[1]
        report = stress.metadata["assessment"]
        baseline = self.results[0]
        self.assertEqual(report["seed"], baseline.metadata["config"]["seed"])
        self.assertAlmostEqual(report["paired_deltas"]["max_liquidity_depletion"],
            stress.metadata["summary"]["max_liquidity_depletion"] - baseline.metadata["summary"]["max_liquidity_depletion"])
        self.assertIn(f"{stress.hourly.liquidity_depletion.max():.2%}", assessment_markdown(report))
        self.assertIn("SIMULATED", assessment_markdown(report))
        self.assertIn("không phải xác suất", assessment_markdown(report))

    def test_baseline_recovery_is_not_falsely_reported_as_zero(self):
        report = self.results[0].metadata["assessment"]
        self.assertFalse(report["comparison"])
        self.assertTrue(any("không gán thời gian phục hồi" in text for text in report["observations"]))

    def test_mismatched_seed_rejected(self):
        with self.assertRaisesRegex(ValueError, "same seed"):
            assess(self.results[1], self.results[2])

    def test_chart_and_table_percent_scaling(self):
        r = self.results[1]
        chart = line_chart(r.hourly, "liquidity_depletion", [r.metadata["scenario"]])
        self.assertAlmostEqual(chart.layer[1].data["Giá trị"].iloc[0], r.hourly.liquidity_depletion.iloc[0] * 100)
        self.assertEqual(chart.layer[0].data.iloc[0]["start"], 3)
        shown = summary_display(self.summary)
        self.assertAlmostEqual(shown["Suy giảm thanh khoản tối đa (%)"].iloc[1], self.summary.max_liquidity_depletion.iloc[1] * 100)

    def test_unobserved_postshock_recovery_explained(self):
        c = replace(self.cfg, steps=8)
        r, _ = experiment(load_data(c), c, [Scenario("custom", shock_step=6, duration=4, depeg=0.01)], 1)
        self.assertIsNone(r[0].metadata["summary"]["recovery_hours"])
        self.assertTrue(any("chưa quan sát đủ" in n for n in r[0].metadata["assessment"]["notes"]))

    def test_export_includes_assessment(self):
        from abm.cache import temporary_workspace
        with temporary_workspace(self.cfg.runtime_dir) as path:
            self.results[1].export(path)
            self.assertTrue((path / "assessment.md").exists())
            self.assertIn("LP rút đồng loạt", (path / "assessment.md").read_text("utf-8"))
