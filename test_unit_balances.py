import unittest
from decimal import Decimal as D

import pandas as pd

from check_unit_balances import build_unit_metrics, build_breakeven


class UnitBalanceTests(unittest.TestCase):
    def sample(self, orders=10, income=100):
        return pd.DataFrame([{"平台": p, "月份": "2026-06", "有效订单": orders,
                              "成本订单数": orders, "收入": income, "推广费用": 10,
                              "成本下限": 40, "成本上限": 50}
                             for p in ["淘宝闪购", "美团外卖", "京东外卖"]])

    def fees(self, value=200):
        return pd.DataFrame([{"月份": "2026-06", "已记录期间费用合计": value}])

    def test_interval_direction_and_ceiling(self):
        units = build_unit_metrics(self.sample())
        self.assertEqual(units.iloc[0]["每单扣推广后余额下限"], D(4))
        self.assertEqual(units.iloc[0]["每单扣推广后余额上限"], D(5))
        row = build_breakeven(units, self.fees(201)).iloc[0]
        self.assertEqual(row["情景保本订单数下限"], 41)
        self.assertEqual(row["情景保本订单数上限"], 51)
        self.assertEqual(row["情景新增订单数下限"], 11)
        self.assertEqual(row["保本所需改善额下限"], D(51))

    def test_zero_orders(self):
        units = build_unit_metrics(self.sample(0))
        self.assertIsNone(units.iloc[0]["每单收入"])
        self.assertIsNone(build_breakeven(units, self.fees()).iloc[0]["情景保本订单数下限"])

    def test_nonpositive_balance(self):
        units = build_unit_metrics(self.sample(income=20))
        row = build_breakeven(units, self.fees()).iloc[0]
        self.assertIsNone(row["情景保本订单数下限"])
        self.assertEqual(row["保本所需改善额下限"], D(290))

    def test_already_break_even(self):
        row = build_breakeven(build_unit_metrics(self.sample()), self.fees(100)).iloc[0]
        self.assertEqual(row["保本所需改善额上限"], 0)
        self.assertEqual(row["情景新增订单数上限"], 0)

    def test_invalid_inputs(self):
        for field, value in [("收入", None), ("成本上限", 30), ("有效订单", 1.5), ("推广费用", -1)]:
            data = self.sample().astype(object)
            data.loc[0, field] = value
            with self.assertRaises(ValueError):
                build_unit_metrics(data)

    def test_missing_platform_and_expense(self):
        units = build_unit_metrics(self.sample())
        with self.assertRaises(ValueError):
            build_breakeven(units.iloc[:2], self.fees())
        with self.assertRaises(ValueError):
            build_breakeven(units, self.fees(None))


if __name__ == "__main__":
    unittest.main()
