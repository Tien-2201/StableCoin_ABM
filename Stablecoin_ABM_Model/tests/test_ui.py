import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest
from abm.scenarios import presets

APP = str(Path(__file__).resolve().parents[1] / "app.py")


class UITests(unittest.TestCase):
    def app(self):
        a = AppTest.from_file(APP, default_timeout=90).run()
        self.assertEqual(len(a.exception), 0)
        return a

    def test_every_preset_updates_displayed_parameters_immediately(self):
        a = self.app().switch_page("app_pages/experiment.py").run()
        for name, s in presets().items():
            with self.subTest(name=name):
                a.selectbox(key="scenario_choice").set_value(name).run()
                self.assertEqual(len(a.exception), 0)
                self.assertAlmostEqual(a.slider(key="depeg_pct").value, s.depeg * 100)
                self.assertAlmostEqual(a.slider(key="lp_pct").value, s.lp_run * 100)
                self.assertAlmostEqual(a.slider(key="migration").value, s.migration)
                self.assertAlmostEqual(a.slider(key="arb_multiplier").value, s.arb_multiplier)

    def test_single_run_charts_report_and_state_survive_navigation(self):
        a = self.app().switch_page("app_pages/experiment.py").run()
        a.selectbox(key="scenario_choice").set_value("combined").run()
        a.button(key="run_experiment").click().run(timeout=90)
        a.switch_page("app_pages/results.py").run()
        self.assertEqual(len(a.exception), 0)
        results, summary = a.session_state["experiment"]
        self.assertEqual(len(results), 2)
        self.assertIn("assessment", results[1].metadata)
        self.assertGreater(len(a.get("vega_lite_chart")), 4)
        self.assertGreater(len(a.get("download_button")), 3)
        a.selectbox(key="results_metric").set_value("mean_slippage_bps").run()
        self.assertEqual(len(a.exception), 0)
        a.switch_page("app_pages/home.py").run()
        a.switch_page("app_pages/experiment.py").run()
        self.assertEqual(a.selectbox(key="scenario_choice").value, "combined")
        self.assertEqual(a.slider(key="lp_pct").value, 40)
        self.assertEqual(len(a.session_state["experiment"][0]), 2)

    def test_batch_all_presets_run_and_each_report_chart_renders(self):
        a = self.app().switch_page("app_pages/experiment.py").run()
        a.button_group(key="run_mode").set_value("Nhiều kịch bản").run()
        a.button(key="select_all").click().run()
        a.button(key="run_experiment").click().run(timeout=90)
        a.switch_page("app_pages/results.py").run()
        self.assertEqual(len(a.exception), 0)
        results, summary = a.session_state["experiment"]
        self.assertEqual(len(results), len(presets()))
        self.assertEqual(summary.scenario.nunique(), len(presets()))
        for name in presets():
            a.multiselect(key="results_visible").set_value([name]).run()
            self.assertEqual(len(a.exception), 0)
            self.assertGreater(len(a.get("vega_lite_chart")), 4)
            self.assertTrue(any("Đánh giá tự động" in s.value for s in a.subheader))

    def test_custom_reset_and_baseline_not_duplicated(self):
        a = self.app().switch_page("app_pages/experiment.py").run()
        a.checkbox(key="custom").check().run()
        a.slider(key="depeg_pct").set_value(7.5).run()
        a.button(key="reset_preset").click().run()
        self.assertEqual(a.slider(key="depeg_pct").value, 1)
        self.assertFalse(a.checkbox(key="custom").value)
        a.selectbox(key="scenario_choice").set_value("baseline").run()
        a.button(key="run_experiment").click().run(timeout=90)
        self.assertEqual(len(a.exception), 0)
        self.assertEqual(len(a.session_state["experiment"][0]), 1)

    def test_glossary_sections_and_empty_results(self):
        a = self.app()
        for section in ["Tham số kịch bản", "Danh mục kịch bản", "Cơ chế & nguồn gốc", "Chỉ số kết quả"]:
            a.button_group(key="home_section").set_value(section).run()
            self.assertEqual(len(a.exception), 0)
        a.switch_page("app_pages/data.py").run()
        self.assertEqual(len(a.exception), 0)
        a.switch_page("app_pages/results.py").run()
        self.assertEqual(len(a.exception), 0)
        self.assertIsNone(a.session_state["experiment"])


if __name__ == "__main__":
    unittest.main()
