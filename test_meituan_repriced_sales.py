import unittest
import pandas as pd
from check_meituan_repriced_sales import summarize_sales


class SalesTests(unittest.TestCase):
    def inputs(self):
        orders = pd.DataFrame({"订单编号": ["a", "b"], "经营归属日期": pd.to_datetime(["2026-08-14", "2026-08-25"])})
        items = pd.DataFrame([
            {"订单编号": "a", "条目序号": 1, "商品名称": "【单人餐】超级自选双拼", "数量": 2},
            {"订单编号": "a", "条目序号": 2, "商品名称": "(单人餐)招牌猪排饭+小串+小吃+饮料", "数量": 1},
            {"订单编号": "b", "条目序号": 1, "商品名称": "【店家主推?】超级自选双拼", "数量": 1}])
        return items, orders

    def test_union_and_quantity(self):
        summary, _ = summarize_sales(*self.inputs())
        union = summary.loc[summary["阶段"].eq("关闭前") & summary["商品组"].eq("三类调价商品合计")].iloc[0]
        self.assertEqual(union["销售份数"], 3)
        self.assertEqual(union["涉及订单数"], 1)
        self.assertEqual(union["订单占比"], 1)
        self.assertTrue(summary.loc[summary["阶段"].eq("过渡期"), "订单占比"].isna().all())

    def test_invalid_inputs(self):
        items, orders = self.inputs()
        for invalid in [items.iloc[:1], items.assign(数量=0), pd.concat([items, items.iloc[:1]])]:
            with self.assertRaises(ValueError):
                summarize_sales(invalid, orders)


if __name__ == "__main__":
    unittest.main()
