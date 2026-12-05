import unittest
import pandas as pd
from check_september_inputs import count_check


class CountChecks(unittest.TestCase):
    def test_zero_and_order_only(self):
        daily = pd.DataFrame({"日期": pd.to_datetime(["2026-09-01", "2026-09-02"]), "有效订单": [1, 0]})
        orders = pd.DataFrame({"日期": pd.to_datetime(["2026-09-01", "2026-09-03"])})
        result = count_check(daily, orders, "日期").set_index("日期")
        self.assertEqual(result.loc[pd.Timestamp("2026-09-02"), "差额"], 0)
        self.assertTrue(pd.isna(result.loc[pd.Timestamp("2026-09-03"), "差额"]))

    def test_missing_daily_count_not_zero(self):
        daily = pd.DataFrame({"日期": pd.to_datetime(["2026-09-25"]), "有效订单": [None]})
        orders = pd.DataFrame({"日期": pd.Series([], dtype="datetime64[ns]")})
        self.assertTrue(pd.isna(count_check(daily, orders, "日期").iloc[0]["差额"]))

    def test_duplicate_daily_rejected(self):
        daily = pd.DataFrame({"日期": pd.to_datetime(["2026-09-01"]*2), "有效订单": [0, 0]})
        with self.assertRaises(ValueError):
            count_check(daily, daily, "日期")


if __name__ == "__main__":
    unittest.main()
