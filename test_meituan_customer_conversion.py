import unittest
import pandas as pd
from check_meituan_customer_conversion import compare_customers


class CustomerTests(unittest.TestCase):
    def data(self):
        return pd.DataFrame({"日期": pd.date_range("2026-08-14", "2026-08-31"), "门店id": "33128323",
            "入店人数": 10, "下单人数": 5, "入店新客": 8, "下单新客": 2, "入店老客": 2, "下单老客": 3})

    def test_flags_not_clipped(self):
        summary, changes, flags = compare_customers(self.data())
        self.assertEqual(len(flags), 18)
        self.assertTrue(summary.loc[summary["客群"].eq("老客"), "下单比率"].eq(1.5).all())
        self.assertTrue(changes["下单比率变化百分点"].eq(0).all())

    def test_missing_and_mismatch(self):
        for data in [self.data().iloc[1:], self.data().assign(下单人数=99), self.data().assign(入店新客=None)]:
            with self.assertRaises(ValueError):
                compare_customers(data)

    def test_zero_group_not_zero_rate(self):
        data = self.data().assign(入店老客=0, 下单老客=0, 入店人数=8, 下单人数=2)
        summary, _, _ = compare_customers(data)
        self.assertTrue(summary.loc[summary["客群"].eq("老客"), "下单比率"].isna().all())


if __name__ == "__main__":
    unittest.main()
