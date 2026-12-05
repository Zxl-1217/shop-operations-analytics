"""京东订单完整性与余额上下限汇总测试。"""

from decimal import Decimal
import unittest

import pandas as pd

from check_jd_balance import summarize_order_costs, build_daily_balances, summarize_monthly


class JdBalanceTests(unittest.TestCase):
    def setUp(self):
        self.raw = pd.DataFrame([{"日期": "2026-06-01", "订单编号": "one", "商品信息": "套餐,10,2", "订单核对状态": "有完成时间"}])
        self.items = pd.DataFrame([{"日期": "2026-06-01", "订单编号": "one", "条目序号": 1, "数量": 2,
                                    "成本状态": "已确认套餐区间", "条目成本下限": Decimal(20), "条目成本上限": Decimal(30)}])
        self.income = pd.DataFrame([{"日期": "2026-06-01", "有效订单": 1, "收入": 100, "门店推广费用": 10,
                                     "扣推广后收入": Decimal(90), "收入检查": "通过", "收入问题": ""}])

    def orders(self):
        return summarize_order_costs(self.raw, self.items)

    def daily(self):
        return build_daily_balances(self.income, self.orders())

    def test_cost_not_multiplied_twice_and_bounds_inverted(self):
        self.assertEqual(self.orders().iloc[0]["订单成本下限"], Decimal(20))
        day = self.daily().iloc[0]
        self.assertEqual(day["余额下限"], Decimal(60))
        self.assertEqual(day["余额上限"], Decimal(70))

    def test_missing_item_blocks_order(self):
        self.raw["商品信息"] = "套餐,10,2/小吃,1,1"
        self.assertIsNone(self.orders().iloc[0]["订单成本下限"])
        self.assertIsNone(self.daily().iloc[0]["余额下限"])

    def test_quantity_mismatch_blocks_order(self):
        self.items["数量"] = 1
        self.assertIsNone(self.orders().iloc[0]["订单成本下限"])

    def test_null_cost_not_partial_sum(self):
        self.items["条目成本下限"] = None
        self.assertIsNone(self.orders().iloc[0]["订单成本下限"])

    def test_unknown_order_blocks_day(self):
        self.raw["订单核对状态"] = "待核验"
        self.assertIsNone(self.daily().iloc[0]["余额下限"])

    def test_zero_orders_keeps_income_and_promotion(self):
        self.raw = self.raw.iloc[:0]
        self.items = self.items.iloc[:0]
        self.income["有效订单"] = 0
        self.income["收入"] = Decimal("2.6")
        self.income["扣推广后收入"] = Decimal("-7.4")
        day = self.daily().iloc[0]
        self.assertEqual(day["成本下限"], Decimal(0))
        self.assertEqual(day["余额下限"], Decimal("-7.4"))

    def test_missing_report_retains_order_date(self):
        self.income = self.income.iloc[:0]
        day = self.daily().iloc[0]
        self.assertEqual(day["每日检查"], "待核验")
        self.assertEqual(day["纳入成本订单数"], 1)

    def test_month_complete_and_missing_day(self):
        daily = pd.concat([self.daily().assign(日期=date) for date in pd.date_range("2026-06-01", "2026-06-30")], ignore_index=True)
        month = summarize_monthly(daily).iloc[0]
        self.assertEqual(month["余额下限"], Decimal(1800))
        self.assertEqual(month["余额上限"], Decimal(2100))
        self.assertIsNone(summarize_monthly(daily.iloc[:-1]).iloc[0]["余额下限"])
        daily.loc[0, "每日检查"] = "待核验"
        self.assertIsNone(summarize_monthly(daily).iloc[0]["余额下限"])

    def test_missing_promo_keeps_cost_blocks_balance(self):
        self.income["收入检查"] = "待核验"
        self.income["门店推广费用"] = None
        self.income["扣推广后收入"] = None
        day = self.daily().iloc[0]
        self.assertEqual(day["成本下限"], Decimal(20))
        self.assertIsNone(day["余额下限"])

    def test_duplicate_item_rejected(self):
        self.items = pd.concat([self.items, self.items])
        with self.assertRaises(ValueError):
            self.orders()


if __name__ == "__main__":
    unittest.main()
