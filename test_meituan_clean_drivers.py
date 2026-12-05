import unittest
from decimal import Decimal as D

from check_meituan_clean_drivers import volume_scenarios


class DriverTests(unittest.TestCase):
    def test_correlated_endpoints_reconcile(self):
        before = {"真实订单数": 100, "正常余额下限": D(100), "正常余额上限": D(200)}
        after = {"真实订单数": 50, "正常余额下限": D(50), "正常余额上限": D(150)}
        result = volume_scenarios(before, after)
        self.assertEqual(len(result), 4)
        for _, row in result.iterrows():
            self.assertEqual(row["订单变化贡献"]+row["每单变化贡献"], row["余额合计变化"])
        self.assertEqual(result["余额合计变化"].min(), D(-150))
        self.assertEqual(result["余额合计变化"].max(), D(50))

    def test_zero_and_reversed_bounds_rejected(self):
        valid = {"真实订单数": 1, "正常余额下限": D(1), "正常余额上限": D(2)}
        for bad in [{**valid, "真实订单数": 0}, {**valid, "正常余额下限": D(3)}]:
            with self.assertRaises(ValueError):
                volume_scenarios(valid, bad)


if __name__ == "__main__":
    unittest.main()
