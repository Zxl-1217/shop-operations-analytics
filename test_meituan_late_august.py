import unittest
import pandas as pd
from check_meituan_late_august import summarize_window


class WindowTests(unittest.TestCase):
    def data(self):
        return pd.DataFrame({"日期": pd.date_range("2026-08-25", periods=2), "营业时段": "09:20-21:00",
            "实际消耗金额": [10, 20], "推广曝光量": [100, 300], "推广进店量": [10, 20],
            "曝光人数": [90, 200], "入店人数": [8, 12], "下单人数": [2, 3],
            "真实出餐订单": [2, 3], "双拼销售份数": [1, 1], "含双拼订单": [1, 1]})

    def test_weighted_and_calendar_average(self):
        result = summarize_window(self.data(), "2026-08-25", "2026-08-26")
        self.assertEqual(result["推广进店率"], 30/400)
        self.assertEqual(result["双拼订单占比"], 2/5)
        self.assertEqual(result["日均点金花费"], 15)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            summarize_window(self.data().iloc[:1], "2026-08-25", "2026-08-26")


if __name__ == "__main__":
    unittest.main()
