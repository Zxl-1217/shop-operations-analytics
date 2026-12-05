import unittest
import pandas as pd
from check_meituan_double_daily import build_daily


class DoubleDailyTests(unittest.TestCase):
    def inputs(self):
        orders = pd.DataFrame({"订单编号": ["a", "b"], "经营归属日期": pd.to_datetime(["2026-08-01", "2026-08-07"])})
        detail = orders.assign(商品组=["超级自选双拼", "其他商品"], 数量=[2, 1])
        return detail, orders, pd.date_range("2026-08-01", "2026-08-31")

    def test_zero_days_and_weighted_rolling(self):
        daily = build_daily(*self.inputs())
        self.assertEqual(daily.iloc[0]["双拼销售份数"], 2)
        self.assertEqual(daily.iloc[6]["近7日订单占比"], 0.5)
        self.assertTrue(pd.isna(daily.iloc[1]["订单占比"]))
        self.assertTrue(pd.isna(daily.iloc[5]["近7日订单占比"]))
        self.assertIn("混合日", daily.iloc[23]["价格阶段"])

    def test_missing_calendar_and_bad_date(self):
        detail, orders, calendar = self.inputs()
        with self.assertRaises(ValueError):
            build_daily(detail, orders, calendar[:-1])
        with self.assertRaises(ValueError):
            build_daily(detail.assign(经营归属日期=pd.Timestamp("2026-08-02")), orders, calendar)


if __name__ == "__main__":
    unittest.main()
