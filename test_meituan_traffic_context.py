import unittest
import pandas as pd
from check_meituan_traffic_context import summarize_funnel


class TrafficTests(unittest.TestCase):
    def data(self):
        return pd.DataFrame({"日期": pd.date_range("2026-08-14", periods=2), "门店id": ["33128323"]*2,
                             "曝光人数": [100, 300], "入店人数": [10, 60], "下单人数": [2, 30]})

    def test_ratio_of_sums(self):
        result = summarize_funnel(self.data(), "2026-08-14", "2026-08-15")
        self.assertEqual(result["入店率"], 70/400)
        self.assertEqual(result["下单率"], 32/70)

    def test_missing_zero(self):
        with self.assertRaises(ValueError):
            summarize_funnel(self.data().iloc[:1], "2026-08-14", "2026-08-15")
        result = summarize_funnel(self.data().assign(曝光人数=0, 入店人数=0, 下单人数=0), "2026-08-14", "2026-08-15")
        self.assertIsNone(result["入店率"])


if __name__ == "__main__":
    unittest.main()
