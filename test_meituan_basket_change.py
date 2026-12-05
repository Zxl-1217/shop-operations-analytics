import unittest
from decimal import Decimal as D

import pandas as pd

from check_meituan_basket_change import basket_labels, compare_groups


class BasketTests(unittest.TestCase):
    def test_decomposition_with_single_period_groups(self):
        orders = pd.DataFrame([{"订单编号": str(i), "阶段": stage, "组合说明": name, "商家应收款": D(value)}
            for i, (stage, name, value) in enumerate([
                ("关闭前", "A", 10), ("关闭前", "B", 20),
                ("关闭后", "A", 14), ("关闭后", "C", 30)])])
        result, summary = compare_groups(orders)
        self.assertEqual(sum(summary["每单变化贡献"]), D(7))
        self.assertEqual(result.set_index("组合说明").loc["A", "组内变化贡献"], D(2))
        with self.assertRaises(ValueError):
            compare_groups(pd.concat([orders, orders.iloc[:1]]))

    def test_basket_sums_quantity_and_ignores_order(self):
        rows = [{"订单编号": "a", "条目序号": i, "商品名称": "饭", "候选标准商品": "饭",
                 "数量": n, "核对状态": "明细标准成本可计算"} for i, n in enumerate([1, 2])]
        data = pd.DataFrame(rows)
        self.assertEqual(basket_labels(data).iloc[0]["可见组合"], (("饭", 3),))
        with self.assertRaises(ValueError):
            basket_labels(data.assign(数量=0))


if __name__ == "__main__":
    unittest.main()
