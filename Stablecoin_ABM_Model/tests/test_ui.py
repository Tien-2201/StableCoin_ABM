import io
import zipfile
import unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from abm.config import load_config
from abm.cache import temporary_workspace

APP = str(Path(__file__).resolve().parents[1] / "app.py")


class UITests(unittest.TestCase):
    def setUp(self):
        cfg = load_config()
        workspace = temporary_workspace(cfg.runtime_dir)
        folder = workspace.__enter__()
        self.runtime_folder = Path(folder)
        self.addCleanup(workspace.__exit__, None, None, None)
        config_patch = patch("abm.ui.load_config", return_value=replace(cfg, runtime_dir=Path(folder)))
        config_patch.start()
        self.addCleanup(config_patch.stop)

    def test_fixed_scenario_results_and_history(self):
        a = AppTest.from_file(APP, default_timeout=120).run()
        a.switch_page("app_pages/recovery.py").run()
        self.assertEqual(len(a.exception), 0)
        self.assertIsNone(a.session_state["recovery_study"])
        self.assertEqual(len(a.selectbox(key="scenario_choice").options), 3)
        a.selectbox(key="scenario_choice").set_value("mild").run()
        self.assertIsNone(a.session_state["recovery_study"])
        self.assertFalse((self.runtime_folder / "scenarios").exists())
        # Form changes are committed together with the submit trigger.
        a.selectbox(key="scenario_choice").set_value("mild")
        a.button(key="run_model").click().run(timeout=120)
        self.assertEqual(len(a.exception), 0)
        result = a.session_state["recovery_study"]
        self.assertEqual(len(result.results), 3)
        self.assertEqual(result.metadata["seeds"], [42, 43, 44])
        self.assertTrue(all(len(r.hourly) == 241 for r in result.results))
        charts = a.get("vega_lite_chart")
        self.assertEqual(len(charts), 9)
        self.assertEqual(len(a.metric), 2)
        self.assertEqual(len(result.baseline_results), 3)
        self.assertEqual(len(result.observed_baseline), 241)
        self.assertEqual(len(a.multiselect), 0)
        self.assertFalse(any(s.key == "analysis_variant" for s in a.selectbox))
        self.assertTrue((Path(result.metadata["config"]["runtime_dir"]) / "scenarios" / result.metadata["study_id"] / "manifest.json").exists())
        with zipfile.ZipFile(io.BytesIO(a.session_state["study_download"])) as z:
            self.assertIn("sessions.csv", z.namelist())
            self.assertIn("base_observed.csv", z.namelist())
            self.assertIn("base_seed42/hourly.csv", z.namelist())
        first_id = result.metadata["study_id"]
        a.button(key="run_model").click().run(timeout=120)
        self.assertEqual(len(a.exception), 0)
        self.assertEqual(first_id, a.session_state["recovery_study"].metadata["study_id"])
        a.switch_page("app_pages/home.py").run()
        a.switch_page("app_pages/recovery.py").run()
        self.assertEqual(len(a.exception), 0)
        self.assertEqual(len(a.get("vega_lite_chart")), 9)
        a.selectbox(key="scenario_choice").set_value("severe").run()
        a.checkbox(key="confidence_enabled").uncheck().run()
        a.checkbox(key="market_enabled").uncheck().run()
        self.assertEqual(first_id, a.session_state["recovery_study"].metadata["study_id"])
        a.selectbox(key="scenario_choice").set_value("severe")
        a.checkbox(key="confidence_enabled").uncheck()
        a.checkbox(key="market_enabled").uncheck()
        a.button(key="run_model").click().run(timeout=120)
        self.assertEqual(len(a.exception), 0)
        self.assertEqual(a.session_state["recovery_study"].metadata["scenarios"][0]["name"], "severe")
        self.assertFalse(any(s.key == "cross_scenario_coin" for s in a.selectbox))
        off = a.session_state["recovery_study"]
        self.assertFalse(off.metadata["config"]["enable_confidence"])
        self.assertFalse(off.metadata["config"]["enable_external_market"])
        a.checkbox(key="confidence_enabled").check().run()
        self.assertEqual(off.metadata["study_id"], a.session_state["recovery_study"].metadata["study_id"])
        a.checkbox(key="confidence_enabled").check()
        a.button(key="run_model").click().run(timeout=120)
        self.assertEqual(len(a.exception), 0)
        self.assertNotEqual(off.metadata["study_id"], a.session_state["recovery_study"].metadata["study_id"])

    def test_glossary_and_full_history_remain_available(self):
        a = AppTest.from_file(APP, default_timeout=90).run()
        for section in ["Tham số kịch bản", "Danh mục kịch bản", "Cơ chế & nguồn gốc"]:
            a.button_group(key="home_section").set_value(section).run()
            self.assertEqual(len(a.exception), 0)
        a.switch_page("app_pages/data.py").run()
        self.assertEqual(len(a.exception), 0)
        self.assertEqual(len(a.get("vega_lite_chart")), 4)
        self.assertEqual(a.slider(key="history_range").value, (0, 695))
        self.assertFalse((Path(APP).parent / "app_pages/experiment.py").exists())
        self.assertFalse((Path(APP).parent / "app_pages/results.py").exists())


if __name__ == "__main__":
    unittest.main()
