import unittest
from dataclasses import replace
from abm.config import load_config
from abm.data import load_data
from abm.scenarios import Scenario
from abm.simulation import run
from abm.assessment import assess, assessment_markdown


class AssessmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = replace(load_config(), holders=12, lps=4, arbitrageurs=2)
        cls.data = load_data(cls.cfg)
        cls.result = run(cls.data, cls.cfg, Scenario("case", sell_ratio=0.2))

    def test_text_uses_final_price_of_actual_run(self):
        text = assessment_markdown(self.result.metadata["assessment"])
        self.assertIn(f"{self.result.hourly.pool_price_USDC.iloc[-1]:.6f}", text)
        self.assertIn("SIMULATED", text)

    def test_no_event_not_called_recovery(self):
        r = run(self.data, self.cfg, Scenario())
        target = r.metadata["coin_metrics"][1]
        if not target["eligible"]:
            self.assertIsNone(target["recovery_hours"])
            self.assertIn("không tính là phục hồi", assessment_markdown(r.metadata["assessment"]))

    def test_unpaired_seed_rejected(self):
        other = run(self.data, replace(self.cfg, seed=43), Scenario())
        with self.assertRaisesRegex(ValueError, "same seed"):
            assess(self.result, other)
