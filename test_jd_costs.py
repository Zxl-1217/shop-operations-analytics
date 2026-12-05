"""京东推广范围、缺失保护及订单成本数量回归测试。"""

import unittest
from decimal import Decimal

import pandas as pd

from shop_analytics.jd import build_jd_daily_income
from check_jd_costs import build_item_costs
from check_jd_package_rules import build_trial_options
import test_jd_package_rules as fixtures


class JdIncomeTests(unittest.TestCase):
    def setUp(self):
        self.daily = pd.DataFrame([{"门店id": "23429767", "日期": "2026-06-01", "有效订单": 1,
                                    "营业额": 100, "支出": 30, "收入": 70, "来源文件": "test"}])
        self.promo = pd.DataFrame([{"门店编码": "23429767", "日期": "2026-06-01", "推广工具或项目": "门店推广", "实际消耗金额": 10, "备注": ""}])

    def result(self):
        return build_jd_daily_income(self.daily, self.promo).iloc[0]

    def test_deduct_once_and_filter_other_platforms(self):
        other = self.promo.copy()
        other["门店编码"] = "33128323"
        third = self.promo.copy()
        third["推广工具或项目"] = "点金推广"
        self.promo = pd.concat([self.promo, other, third])
        self.assertEqual(self.result()["扣推广后收入"], Decimal(60))

    def test_recorded_zero_is_valid(self):
        self.promo["实际消耗金额"] = 0
        self.assertEqual(self.result()["扣推广后收入"], Decimal(70))

    def test_missing_not_zero(self):
        self.promo = self.promo.iloc[:0]
        self.assertEqual(self.result()["收入检查"], "待核验")
        self.assertIsNone(self.result()["扣推广后收入"])

    def test_invalid_amounts(self):
        for value in [None, float("inf"), -1, "bad"]:
            with self.subTest(value=value):
                self.promo["实际消耗金额"] = value
                self.assertIsNone(self.result()["扣推广后收入"])

    def test_duplicate_normalized_dates(self):
        other = self.promo.copy()
        other["日期"] = "2026-06-01"
        self.promo = pd.concat([self.promo, other])
        with self.assertRaises(ValueError):
            self.result()

    def test_income_identity(self):
        self.daily["收入"] = 69
        self.assertIsNone(self.result()["扣推广后收入"])


class JdItemTests(unittest.TestCase):
    def setUp(self):
        self.costs = fixtures.JdRulesTests().costs()
        self.options = build_trial_options(self.costs, pd.Timestamp("2026-06-01"), pd.Timestamp("2026-08-31"))

    def item(self, text, status="有完成时间", date="2026-06-01"):
        orders = pd.DataFrame([{"日期": date, "订单编号": "test", "商品信息": text, "订单核对状态": status}])
        return build_item_costs(orders, self.costs, self.options)

    def test_package_quantity(self):
        row = self.item("【超值自选】双人餐 2人份,54.8,3").iloc[0]
        self.assertEqual(row["成本状态"], "已确认套餐区间")
        self.assertEqual(row["条目成本下限"], Decimal(12))
        self.assertEqual(row["条目成本上限"], Decimal(12))

    def test_regular_quantity(self):
        row = self.item("可口可乐 1罐（1罐）,3.5,2").iloc[0]
        self.assertEqual(row["条目成本下限"], Decimal(6))

    def test_unknown_alias_not_priced(self):
        row = self.item("未经确认的新商品 1人份（1人份）,30,1").iloc[0]
        self.assertEqual(row["成本状态"], "待核验")
        self.assertIsNone(row["条目成本下限"])

    def test_confirmed_alias_and_period(self):
        text = "日式烤肉&厚切猪排双拼饭 1人份（1人份）,30,1"
        self.assertEqual(self.item(text).iloc[0]["成本状态"], "标准商品成本")
        row = self.item(text, date="2026-09-01").iloc[0]
        self.assertEqual(row["成本状态"], "标准商品成本")
        row = self.item(text, date="2026-10-01").iloc[0]
        self.assertEqual(row["成本状态"], "待核验")

    def test_cancelled_not_costed(self):
        self.assertTrue(self.item("可口可乐 1罐（1罐）,3.5,1", "已确认取消").empty)

    def test_unconfirmed_date_not_priced(self):
        row = self.item("【超值自选】双人餐 2人份,54.8,1", date="2026-10-01").iloc[0]
        self.assertEqual(row["成本状态"], "待核验")

    def test_wrong_package_spec_not_priced(self):
        row = self.item("【超值自选】双人餐 1人份,54.8,1").iloc[0]
        self.assertEqual(row["成本状态"], "待核验")

    def test_september_package_confirmed(self):
        row = self.item("【超值自选】双人餐 2人份,54.8,1", date="2026-09-30").iloc[0]
        self.assertEqual(row["成本状态"], "已确认套餐区间")

    def test_skewer_unit(self):
        row = self.item("鸡肉脆骨丸1串 1串（1串）,5.8,1", date="2026-09-18").iloc[0]
        self.assertEqual(row["成本状态"], "标准商品成本")
        self.assertEqual(row["条目成本下限"], Decimal(3))


if __name__ == "__main__":
    unittest.main()
