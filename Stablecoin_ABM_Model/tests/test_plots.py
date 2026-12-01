import unittest
from types import SimpleNamespace

import pandas as pd

from abm.liquidity import liquidity_comparison


class LiquidityPlotTests(unittest.TestCase):
    def test_comparison_preserves_growth_and_averages_by_hour(self):
        def result(hours, depletion):
            return SimpleNamespace(hourly=pd.DataFrame({
                "elapsed_hours": hours, "liquidity_depletion": depletion}))

        runs = [result([0, 1, 2], [0., .4, -.02]),
                result([2, 0, 1], [-.04, 0., .2])]
        baseline = [result([0, 1, 2], [0., 0., -.01])]
        frame = liquidity_comparison(runs, baseline)
        self.assertEqual(frame["Giờ"].tolist(), [0, 1, 2])
        for actual, expected in zip(frame["Kịch bản"], [100., 70., 103.]):
            self.assertAlmostEqual(actual, expected)
        self.assertAlmostEqual(frame["Base mô phỏng"].iloc[-1], 101.)
        self.assertAlmostEqual(frame["Thay đổi kịch bản (%)"].iloc[-1], 3.)
