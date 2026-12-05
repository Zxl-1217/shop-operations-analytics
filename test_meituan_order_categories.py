import unittest

import pandas as pd

from check_meituan_order_categories import classify_orders


class CategoryTests(unittest.TestCase):
    def classify(self, entries):
        data = pd.DataFrame([{"订单编号": "a", "条目序号": i, "商品名称": name,
            "候选标准商品": standard, "数量": qty, "核对状态": "明细标准成本可计算"}
            for i, (name, standard, qty) in enumerate(entries)])
        return classify_orders(data).iloc[0]

    def test_priority_and_counts(self):
        pork = "(单人餐)招牌猪排饭+小串+小吃+饮料"
        self.assertEqual(self.classify([(pork, "猪排套餐", 2)])["订单大类"], "多份主食（无双人套餐）")
        self.assertEqual(self.classify([(pork, "猪排套餐", 1), ("小吃", "小吃", 3)])["订单大类"], "单份单人套餐")
        self.assertEqual(self.classify([("【超值自选】双人餐", "双人餐", 1), (pork, "猪排套餐", 1)])["可识别主食份数"], 3)
        self.assertEqual(self.classify([("【超值自选】双人餐", "双人餐", 1), (pork, "猪排套餐", 1)])["订单大类"], "含双人套餐")

    def test_single_rice_and_other(self):
        self.assertEqual(self.classify([("【单人餐】超级自选双拼", "猪排+鸡排", 1)])["订单大类"], "单份饭")
        self.assertEqual(self.classify([("猪排饭", "猪排饭", 2)])["订单大类"], "多份主食（无双人套餐）")
        self.assertEqual(self.classify([("米饭", "米饭", 2)])["订单大类"], "其他商品")


if __name__ == "__main__":
    unittest.main()
