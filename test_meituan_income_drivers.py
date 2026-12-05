import unittest
from decimal import Decimal
import pandas as pd

from check_meituan_income_drivers import BASE, SERVICE, normalize_report


class IncomeDriverTests(unittest.TestCase):
    def sample(self):
        row = {k: 0 for k in BASE}
        row.update({"日期": "20260601", "门店id": "33128323", "商品原价": 100,
                    "包装费": 2, "优惠前总额": 102, "商家活动支出": 40,
                    "其它支出": -2, "佣金": 3, "配送服务费": 7,
                    "补贴及支出": 48, "营业收入": 54, "有效订单": 2})
        return pd.DataFrame([row])

    def test_equivalent_formats(self):
        split = self.sample()
        combined = split.drop(columns=["佣金", "配送服务费"]).assign(**{SERVICE: 10})
        for data in [split, combined]:
            row = normalize_report(data).iloc[0]
            self.assertEqual(row["统一平台服务费"], Decimal(10))
            self.assertEqual(row["其它支出"], Decimal(-2))

    def test_conflicting_formats(self):
        with self.assertRaises(ValueError):
            normalize_report(self.sample().assign(**{SERVICE: 11}))

    def test_missing_fee_not_zero(self):
        with self.assertRaises(ValueError):
            normalize_report(self.sample().drop(columns=["配送服务费"]))

    def test_reconciliation_and_duplicate(self):
        with self.assertRaises(ValueError):
            normalize_report(self.sample().assign(营业收入=55))
        with self.assertRaises(ValueError):
            normalize_report(pd.concat([self.sample(), self.sample()]))

    def test_confirmed_zero_only(self):
        zero = self.sample().astype(object)
        zero.loc[0, BASE + ["佣金", "配送服务费"]] = None
        zero.loc[0, "日期"] = "20260621"
        self.assertEqual(normalize_report(zero).iloc[0]["营业收入"], 0)
        zero.loc[0, "日期"] = "20260620"
        with self.assertRaises(ValueError):
            normalize_report(zero)
        with self.assertRaises(ValueError):
            normalize_report(self.sample().assign(日期="20260621"))


if __name__ == "__main__":
    unittest.main()
