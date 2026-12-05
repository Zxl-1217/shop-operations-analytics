import unittest
from decimal import Decimal
import pandas as pd
from check_meituan_campaign_margin import calculate_headroom
from check_meituan_campaign import FLAGS


class MarginTests(unittest.TestCase):
    def sample(self):
        return pd.DataFrame([{"订单编号": "a", "经营归属日期": pd.Timestamp("2026-07-22"),
                              FLAGS[0]: "否", FLAGS[1]: "是", "商品原价": 40, "包装费": 0,
                              "商家活动支出": 20, "订单成本下限": 10, "订单成本上限": 13}])

    def test_bounds_and_missing_final(self):
        row = calculate_headroom(self.sample()).iloc[0]
        self.assertEqual(row["平台费前剩余下限"], Decimal(7))
        self.assertEqual(row["平台费前剩余上限"], Decimal(10))
        self.assertIsNone(row["最终贡献"])
        self.assertEqual(row["订单组"], "有活动标记")

    def test_negative_is_not_clipped(self):
        row = calculate_headroom(self.sample().assign(商家活动支出=35)).iloc[0]
        self.assertEqual(row["平台费前剩余上限"], -5)

    def test_invalid_inputs(self):
        for field, value in [("包装费", None), ("订单成本上限", 9), (FLAGS[0], None)]:
            data = self.sample().astype(object)
            data.loc[0, field] = value
            with self.assertRaises(ValueError):
                calculate_headroom(data)
        with self.assertRaises(ValueError):
            calculate_headroom(pd.concat([self.sample(), self.sample()]))


if __name__ == "__main__":
    unittest.main()
