"""Daily balance completeness and interval regression tests."""

import unittest
from decimal import Decimal

import pandas as pd

from check_meituan_balance import build_daily_balances, summarize_balance_months


class BalanceTests(unittest.TestCase):
    def setUp(self):
        date = pd.Timestamp("2026-07-01")
        self.income = pd.DataFrame([{
            "日期": date, "充值还原后收入": 100, "点金推广计入费用": 10,
            "收入检查": "通过", "是否推广估算": False,
        }])
        self.orders = pd.DataFrame([{
            "订单编号": "one", "经营归属日期": date,
            "订单成本下限": Decimal("20"), "订单成本上限": Decimal("30"),
            "区间条目数": 1, "订单成本检查": "含缺选菜区间",
        }])
        self.checks = pd.DataFrame([{
            "日期": date, "纳入成本订单数": 1, "数量检查": "通过",
        }])

    def calculate(self):
        return build_daily_balances(self.income, self.orders, self.checks)

    def test_interval_direction(self):
        row = self.calculate().iloc[0]
        self.assertEqual(row["余额下限"], Decimal("60"))
        self.assertEqual(row["余额上限"], Decimal("70"))

    def test_missing_promo_preserves_cost_but_blocks_month(self):
        self.income.loc[0, "点金推广计入费用"] = None
        daily = self.calculate()
        self.assertEqual(daily.iloc[0]["成本下限"], Decimal("20"))
        self.assertTrue(pd.isna(daily.iloc[0]["余额下限"]))
        monthly = summarize_balance_months(daily)
        self.assertTrue(pd.isna(monthly.iloc[0]["余额上限"]))

    def test_confirmed_zero_orders(self):
        self.orders = self.orders.iloc[:0]
        self.checks.loc[0, "纳入成本订单数"] = 0
        self.checks.loc[0, "数量检查"] = "零单一致"
        self.assertEqual(self.calculate().iloc[0]["成本下限"], Decimal("0"))

    def test_missing_orders_not_zero(self):
        self.orders = self.orders.iloc[:0]
        row = self.calculate().iloc[0]
        self.assertEqual(row["核对状态"], "待核验")
        self.assertTrue(pd.isna(row["成本下限"]))

    def test_invalid_cost_blocks_balance(self):
        self.orders.loc[0, "订单成本检查"] = "待核验"
        self.assertTrue(pd.isna(self.calculate().iloc[0]["余额下限"]))

    def test_partial_month_and_internal_gap(self):
        daily = self.calculate()
        self.assertEqual(summarize_balance_months(daily).iloc[0]["月度状态"], "阶段汇总，非整月")
        other = daily.copy()
        other["日期"] += pd.Timedelta(days=2)
        monthly = summarize_balance_months(pd.concat([daily, other]))
        self.assertTrue(pd.isna(monthly.iloc[0]["余额下限"]))

    def test_duplicate_order_rejected(self):
        self.orders = pd.concat([self.orders, self.orders])
        with self.assertRaises(ValueError):
            self.calculate()


if __name__ == "__main__":
    unittest.main()
