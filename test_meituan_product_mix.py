import unittest
import pandas as pd

from check_meituan_product_mix import build_mix, KEYS


class MixTests(unittest.TestCase):
    def sample(self):
        items = pd.DataFrame([
            ["a", 1, "(单人餐)招牌鳗鱼饭+小串+小吃+饮料", "鳗鱼单人套餐", 2, "缺选菜，保留已确认区间"],
            ["a", 2, "米饭", "米饭", 1, "明细标准成本可计算"],
            ["b", 1, "【热销?】招牌鳗鱼饭+小串+小吃+饮料", "鳗鱼单人套餐", 1, "缺选菜，保留已确认区间"],
            ["c", 1, "【单人餐】超级自选双拼", "猪排+烤肉双拼饭", 1, "明细标准成本可计算"],
        ], columns=KEYS)
        orders = pd.DataFrame({"订单编号": ["a", "b", "c"], "经营归属日期": pd.to_datetime(["2026-07-01"]*3)})
        return items, orders

    def test_quantities_orders_and_aliases(self):
        detail, months, categories, products = build_mix(*self.sample())
        row = months.iloc[0]
        self.assertEqual(row["成本订单数"], 3)
        self.assertEqual(row["购买单位数"], 5)
        self.assertEqual(row["套餐购买单位数"], 3)
        self.assertEqual(row["含套餐订单数"], 2)
        self.assertEqual(row["缺选菜订单数"], 2)
        self.assertEqual(products.loc[products["分析商品"].eq("鳗鱼单人套餐"), "购买单位数"].iloc[0], 3)
        self.assertEqual(detail.loc[detail["商品名称"].eq("米饭"), "结构分类"].iloc[0], "其他单点商品")
        self.assertEqual(categories["涉及订单数"].sum(), 4)

    def test_business_date(self):
        items, orders = self.sample()
        orders.loc[0, "经营归属日期"] = pd.Timestamp("2026-06-30")
        _, months, _, _ = build_mix(items, orders)
        self.assertEqual(months.set_index("月份").loc["2026-06", "购买单位数"], 3)

    def test_duplicate_and_missing_order(self):
        items, orders = self.sample()
        with self.assertRaises(ValueError):
            build_mix(pd.concat([items, items.iloc[:1]]), orders)
        with self.assertRaises(ValueError):
            build_mix(items, orders.iloc[:2])

    def test_invalid_quantity_and_status(self):
        for field, value in [("数量", 0), ("数量", 1.5), ("核对状态", "待确认")]:
            items, orders = self.sample()
            items = items.astype(object)
            items.loc[0, field] = value
            with self.assertRaises(ValueError):
                build_mix(items, orders)

    def test_unknown_missing_selection(self):
        items, orders = self.sample()
        items.loc[0, "商品名称"] = "未知套餐"
        with self.assertRaises(ValueError):
            build_mix(items, orders)


if __name__ == "__main__":
    unittest.main()
