import unittest
from decimal import Decimal as D

import pandas as pd

from check_meituan_promotion_change import summarize_period


class PeriodTests(unittest.TestCase):
    def data(self):
        return pd.DataFrame([{"日期": pd.Timestamp(day), "有效订单": count,
            "纳入成本订单数": count, "缺选菜套餐条目数": 0,
            "充值还原后收入": D("20"), "点金推广计入费用": D("2"),
            "成本下限": D("4"), "成本上限": D("6"),
            "余额下限": D("12"), "余额上限": D("14"),
            "是否推广估算": False, "核对状态": "可计算"}
            for day, count in [("2026-08-14", 2), ("2026-08-15", 0)]])

    def test_calendar_average(self):
        result = summarize_period(self.data(), "2026-08-14", "2026-08-15")
        self.assertEqual(result["日均订单"], D(1))
        self.assertEqual(result["日均余额下限"], D(12))
        self.assertEqual(result["每单余额上限"], D(14))

    def test_missing_duplicate_and_invalid(self):
        data = self.data()
        for bad in [data.iloc[:1], pd.concat([data, data.iloc[:1]]),
                    data.assign(核对状态="待核验"), data.assign(余额上限=D(99)),
                    data.assign(有效订单=-1), data.assign(点金推广计入费用=None)]:
            with self.assertRaises(ValueError):
                summarize_period(bad, "2026-08-14", "2026-08-15")

    def test_zero_denominator(self):
        result = summarize_period(self.data().assign(有效订单=0), "2026-08-14", "2026-08-15")
        self.assertIsNone(result["每单余额下限"])


if __name__ == "__main__":
    unittest.main()
