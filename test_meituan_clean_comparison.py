import unittest
from decimal import Decimal as D

import pandas as pd

from check_meituan_clean_comparison import summarize_clean_period


class CleanPeriodTests(unittest.TestCase):
    def data(self):
        return pd.DataFrame([{"日期": pd.Timestamp("2026-08-21"), "有效订单": 3,
            "真实有效订单": 2, "纳入成本订单数": 2, "自刷订单数": 1,
            "经营调整后收入": D(50), "自刷直接费用": D(5), "点金推广计入费用": D(10),
            "成本下限": D(12), "成本上限": D(16), "余额下限": D(24), "余额上限": D(28), "核对状态": "可计算"}])

    def test_separates_real_fee(self):
        result = summarize_clean_period(self.data(), "2026-08-21", "2026-08-21")
        self.assertEqual(result["实际余额下限"], D(24))
        self.assertEqual(result["正常余额下限"], D(29))
        self.assertEqual(result["正常每单余额下限"], D("14.5"))

    def test_missing_dates_or_invalid_identity(self):
        with self.assertRaises(ValueError):
            summarize_clean_period(self.data(), "2026-08-21", "2026-08-22")
        for data in [self.data().assign(真实有效订单=3), self.data().assign(余额上限=99), self.data().assign(自刷直接费用=None)]:
            with self.assertRaises(ValueError):
                summarize_clean_period(data, "2026-08-21", "2026-08-21")

    def test_zero_orders_preserves_calendar_day(self):
        data = self.data().assign(有效订单=0, 真实有效订单=0, 纳入成本订单数=0, 自刷订单数=0)
        result = summarize_clean_period(data, "2026-08-21", "2026-08-21")
        self.assertIsNone(result["正常每单余额下限"])
        self.assertEqual(result["天数"], 1)


if __name__ == "__main__":
    unittest.main()
