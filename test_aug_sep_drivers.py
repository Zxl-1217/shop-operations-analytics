import unittest
from decimal import Decimal as D
from check_aug_sep_drivers import bridge


class BridgeTests(unittest.TestCase):
    def row(self, n, core, fee):
        return {"订单数": n, "费用前贡献下限": D(core), "费用前贡献上限": D(core),
                "推广费": D(fee), "代运营费": D(0), "自刷直接费用": D(0),
                "余额下限": D(core)-D(fee), "余额上限": D(core)-D(fee)}

    def test_identity(self):
        rows = bridge(self.row(10, 100, 20), self.row(5, 60, 10))
        for _, r in rows.iterrows():
            self.assertEqual(r["订单量变化"], D(-50))
            self.assertEqual(r["每单变化"], D(10))
            self.assertEqual(r["推广变化"], D(10))
            self.assertEqual(r["余额变化"], D(-30))

    def test_zero_not_invented(self):
        with self.assertRaises(ValueError):
            bridge(self.row(0, 0, 20), self.row(5, 60, 10))

    def test_bad_identity(self):
        row = self.row(10, 100, 20)
        row["余额下限"] = D(100)
        with self.assertRaises(ValueError):
            bridge(row, self.row(5, 60, 10))

    def test_intervals_four_correlated_scenarios(self):
        a, b = self.row(10, 100, 20), self.row(5, 60, 10)
        a.update(费用前贡献上限=D(120), 余额上限=D(100))
        b.update(费用前贡献上限=D(80), 余额上限=D(70))
        r = bridge(a, b)
        self.assertEqual(len(r), 4)
        self.assertEqual(min(r["余额变化"]), D(-50))
        self.assertEqual(max(r["余额变化"]), D(-10))


if __name__ == "__main__":
    unittest.main()
