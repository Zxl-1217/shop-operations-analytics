import unittest
from decimal import Decimal
import pandas as pd
from check_meituan_package_bounds import build_missing_package_bounds


class PackageBoundsTests(unittest.TestCase):
    def sample(self):
        return pd.DataFrame([{
            "日期": "20260801", "订单编号": "sample", "订单状态": "已完成",
            "商品描述": "样例", "商品名称": "【超值自选】双人餐", "规格": "2人份",
            "选项原文": "", "数量": 2, "单价": "50", "来源文件": "fixture.csv"
        }])

    def test_quantity_not_serving_size(self):
        result = build_missing_package_bounds(self.sample())
        self.assertEqual(result.iloc[0]["条目成本下限"], Decimal("25.2420"))
        self.assertEqual(result.iloc[0]["条目成本上限"], Decimal("40.3660"))

    def test_skip_cancelled_and_known_choices(self):
        for column, value in [("订单状态", "已取消"), ("选项原文", "鲜切蒲烧鳗鱼饭")]:
            data = self.sample()
            data.loc[0, column] = value
            self.assertTrue(build_missing_package_bounds(data).empty)

    def test_original_item_number_preserved(self):
        data = pd.concat([self.sample(), self.sample()], ignore_index=True)
        data.loc[0, "商品名称"] = "米饭"
        result = build_missing_package_bounds(data)
        self.assertEqual(result.iloc[0]["条目序号"], 2)

    def test_distinct_double_packages(self):
        data = self.sample()
        data.loc[0, "商品名称"] = "【随心配双人餐】自选主食2份+小吃自选×3"
        self.assertEqual(build_missing_package_bounds(data).iloc[0]["条目成本上限"], Decimal("62.6680"))

    def test_invalid_quantity(self):
        data = self.sample()
        data.loc[0, "数量"] = 0
        with self.assertRaises(ValueError):
            build_missing_package_bounds(data)

    def test_pork_package_missing_choices(self):
        data = self.sample()
        data.loc[0, "商品名称"] = "(单人餐)招牌猪排饭+小串+小吃+饮料"
        data.loc[0, "数量"] = 1
        result = build_missing_package_bounds(data).iloc[0]
        fixed = Decimal("5.6665") + Decimal("1.6500") + Decimal("1.8330")
        self.assertEqual(result["条目成本下限"], fixed + Decimal("0.3460") + Decimal("0.9000"))
        self.assertEqual(result["条目成本上限"], fixed + Decimal("3.7170") + Decimal("1.7000"))
        data.loc[0, "选项原文"] = "鸡肉脆骨丸1串,软糯大福1个,百事可乐"
        self.assertTrue(build_missing_package_bounds(data).empty)


if __name__ == "__main__":
    unittest.main()
