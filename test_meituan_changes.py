import unittest
from decimal import Decimal as D

import pandas as pd

from check_meituan_changes import decompose_changes


class ChangeTests(unittest.TestCase):
    def sample(self):
        return pd.DataFrame([
            ["美团外卖", "2026-06", 10, 9, 200, 20, 80, 100],
            ["美团外卖", "2026-07", 20, 20, 360, 60, 180, 240],
        ], columns=["平台", "月份", "有效订单", "成本订单数", "收入", "推广费用", "成本下限", "成本上限"])

    def test_cross_endpoints(self):
        _, result = decompose_changes(self.sample(), "2026-06", "2026-07")
        self.assertEqual(list(result["余额影响下限"]), [D(-2), D(-4), D(-1), D(-7)])
        self.assertEqual(list(result["余额影响上限"]), [D(-2), D(1), D(-1), D(-2)])

    def test_point_costs(self):
        data = self.sample()
        data["成本上限"] = data["成本下限"]
        _, result = decompose_changes(data, "2026-06", "2026-07")
        self.assertTrue(result["余额影响下限"].equals(result["余额影响上限"]))

    def test_reverse_changes(self):
        _, forward = decompose_changes(self.sample(), "2026-06", "2026-07")
        _, reverse = decompose_changes(self.sample(), "2026-07", "2026-06")
        self.assertEqual(list(reverse["余额影响下限"]), list(-forward["余额影响上限"]))

    def test_zero_orders(self):
        data = self.sample()
        data.loc[0, ["有效订单", "成本订单数"]] = 0
        with self.assertRaises(ValueError):
            decompose_changes(data, "2026-06", "2026-07")

    def test_missing_duplicate_or_same_month(self):
        for data, base, target in [(self.sample().iloc[:1], "2026-06", "2026-07"),
                                   (pd.concat([self.sample(), self.sample()]), "2026-06", "2026-07"),
                                   (self.sample(), "2026-06", "2026-06")]:
            with self.assertRaises(ValueError):
                decompose_changes(data, base, target)


if __name__ == "__main__":
    unittest.main()
