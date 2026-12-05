import unittest
from decimal import Decimal as D
from check_meituan_negative_orders import explain_order


class NegativeOrderTests(unittest.TestCase):
    def test_extras_turn_negative(self):
        row = explain_order(15, -1, -4, -8, 10, 12)
        self.assertEqual(row["平台费前剩余下限"], 8)
        self.assertEqual(row["平台费后剩余下限"], 3)
        self.assertEqual(row["已知贡献下限"], -5)
        self.assertEqual(row["已知贡献上限"], -3)
        self.assertEqual(row["账面阶段"], "平台费后非负，关联附加交易后转负")

    def test_refund_not_double_counted(self):
        row = explain_order(15,-1,-4,D('-8')+D('7'),10,12)
        self.assertEqual(row["贡献状态"], "非负")
        self.assertEqual(row["已知贡献下限"], 2)

    def test_cross_zero_and_zero_boundary(self):
        self.assertEqual(explain_order(15,-1,-4,-4,10,12)["贡献状态"], "跨零区间")
        self.assertEqual(explain_order(15,-1,-4,-3,10,12)["贡献状态"], "非负")

    def test_platform_and_pre_platform_stages(self):
        self.assertEqual(explain_order(8,-1,-4,0,10,12)["账面阶段"], "扣平台费后已明确为负")
        self.assertEqual(explain_order(3,-1,-4,0,10,12)["账面阶段"], "扣平台费前已不足覆盖标准成本")
        self.assertEqual(explain_order(11,-1,-4,-3,10,12)["账面阶段"], "平台费后跨零，关联附加交易后明确为负")

    def test_invalid_costs_or_missing_amount(self):
        with self.assertRaises(ValueError):
            explain_order(10,-1,-4,0,12,10)
        with self.assertRaises(ValueError):
            explain_order(10,None,-4,0,10,12)


if __name__ == "__main__":
    unittest.main()
