import unittest
import pandas as pd
from shop_analytics.order_items import build_package_components
from check_jd_costs import CONFIRMED_ALIASES


class ConfirmedCosts(unittest.TestCase):
    def rows(self):
        text = "主食+小串:香酥厚切猪排饭_2,主食+小串:鸡肉脆骨丸1串_2,小吃:日式天妇罗蟹柳1枚_1,小吃:酥脆天妇罗虾1只_1,饮料-常温冰镇请备注:百事可乐_2"
        return pd.DataFrame([{"门店编号": "1340420983", "订单单号": "8072676211004716464",
            "条目序号": n, "下单日期": pd.Timestamp("2026-09-18"), "数量": 1,
            "套餐选项原文": text, "商品原文名称": "猪排套餐", "来源文件": "test"} for n in [2, 4]])

    def test_totals_and_preserve_original(self):
        rows = self.rows()
        before = rows.copy(deep=True)
        result = build_package_components(rows)
        actual = result.groupby("组件原文名称")["组件实际数量"].sum().to_dict()
        self.assertEqual(actual, {"香酥厚切猪排饭": 2, "鸡肉脆骨丸1串": 2,
            "日式天妇罗蟹柳1枚": 1, "酥脆天妇罗虾1只": 1, "百事可乐": 2})
        pd.testing.assert_frame_equal(rows, before)

    def test_changed_source_rejected(self):
        rows = self.rows()
        rows.loc[0, "数量"] = 2
        with self.assertRaises(ValueError):
            build_package_components(rows)
        with self.assertRaises(ValueError):
            build_package_components(self.rows().iloc[:1])

    def test_cheese_mapping(self):
        self.assertEqual(CONFIRMED_ALIASES["香浓拉丝芝士1片"], "香浓拉丝芝士")


if __name__ == "__main__":
    unittest.main()
