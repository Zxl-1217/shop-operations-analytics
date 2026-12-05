"""共同费用只扣一次、缺失不填零及月份归属测试。"""

from decimal import Decimal
import unittest

import pandas as pd

from check_same_store_expenses import BASE_ITEMS, normalize_expenses, deduct_recorded_expenses


class ExpensesTests(unittest.TestCase):
    def setUp(self):
        self.raw = pd.DataFrame([{"所属月份": "2026-07-01", "门店编码": "1340420983", "费用项目": name,
                                  "金额": value, "分摊说明": "这些费用是整店总额", "备注": ""}
                                 for name, value in zip(BASE_ITEMS, [2166.7, 5000, 484])])
        self.balances = pd.DataFrame([{"月份": "2026-07", "可汇总平台数": 3, "推广估算天数": 0,
                                       "同店余额下限": Decimal(3000), "同店余额上限": Decimal(3500),
                                       "汇总检查": "通过", "问题说明": ""}])

    def result(self):
        return deduct_recorded_expenses(self.balances, normalize_expenses(self.raw)).iloc[0]

    def test_deduct_once_not_three_times(self):
        row = self.result()
        self.assertEqual(row["已记录期间费用合计"], Decimal("7650.7"))
        self.assertEqual(row["扣已记录费用后余额下限"], Decimal("-4650.7"))
        self.assertEqual(row["扣已记录费用后余额上限"], Decimal("-4150.7"))

    def test_cross_platform_duplicate_rejected(self):
        other = self.raw.iloc[:1].copy()
        other["门店编码"] = "33128323"
        self.raw = pd.concat([self.raw, other])
        with self.assertRaises(ValueError):
            self.result()

    def test_missing_not_zero(self):
        self.raw = self.raw.iloc[:2]
        self.assertIsNone(self.result()["扣已记录费用后余额下限"])
        self.assertIn("水电费", self.result()["费用问题"])

    def test_recorded_zero_valid(self):
        self.raw["金额"] = 0
        self.assertEqual(self.result()["扣已记录费用后余额下限"], Decimal(3000))

    def test_invalid_amount_blocked(self):
        for value in [None, -1, float("inf")]:
            self.raw["金额"] = value
            self.assertIsNone(self.result()["扣已记录费用后余额下限"])

    def test_wrong_month_not_deducted(self):
        self.raw["所属月份"] = "2026-06-01"
        self.assertIsNone(self.result()["扣已记录费用后余额下限"])

    def test_unknown_fee_requires_review(self):
        extra = self.raw.iloc[:1].copy()
        extra["费用项目"] = "推广费"
        self.raw = pd.concat([self.raw, extra])
        self.assertIsNone(self.result()["扣已记录费用后余额下限"])

    def test_incomplete_platform_balance_blocked(self):
        self.balances["汇总检查"] = "待核验"
        self.assertIsNone(self.result()["扣已记录费用后余额下限"])

    def test_unknown_scope_blocked(self):
        self.raw["分摊说明"] = "部分费用"
        self.assertIsNone(self.result()["扣已记录费用后余额下限"])

    def test_water_allocation_label_is_scoped(self):
        records = normalize_expenses(self.raw)
        water = records.loc[records["费用项目"].eq("水电费")].iloc[0]
        self.assertIn("平均分摊", water["金额口径"])
        self.assertEqual(water["计入金额"], Decimal(484))
        self.raw["所属月份"] = "2026-09-01"
        self.assertFalse(normalize_expenses(self.raw)["金额口径"].str.contains("平均分摊").any())


if __name__ == "__main__":
    unittest.main()
