import unittest
import pandas as pd
from check_meituan_september_sales import summarize


class SalesTests(unittest.TestCase):
    def test_overlap_and_zero_day(self):
        orders = pd.DataFrame({"订单编号": ["a", "b"], "经营归属日期": pd.to_datetime(["2026-09-01"]*2)})
        items = pd.DataFrame({"订单编号": ["a", "a", "b"], "条目序号": [1, 2, 1],
            "商品名称": ["【单人餐】超级自选双拼", "(单人餐)招牌猪排饭+小串+小吃+饮料", "米饭"], "数量": [2, 1, 1]})
        t, p, _ = summarize(items, orders, [("有单", "2026-09-01", "2026-09-01"), ("零单", "2026-09-02", "2026-09-02")])
        self.assertEqual(t.iloc[0]["含四款订单"], 1)
        self.assertEqual(t.iloc[0]["不含四款订单"], 1)
        self.assertEqual(p.loc[p["阶段"].eq("有单") & p["商品组"].eq("超级自选双拼"), "份数"].iloc[0], 2)
        self.assertTrue(pd.isna(t.iloc[1]["含四款占比"]))
        with self.assertRaises(ValueError):
            summarize(pd.concat([items, items]), orders, [("x", "2026-09-01", "2026-09-01")])


if __name__ == "__main__":
    unittest.main()
