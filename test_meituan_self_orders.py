import unittest

import pandas as pd

from check_meituan_self_orders import SELF_ORDERS, exclude_self_orders


class SelfOrderTests(unittest.TestCase):
    def test_all_confirmed_excluded_without_mutation(self):
        frame = pd.DataFrame({"订单编号": sorted(SELF_ORDERS)+["ID:normal"], "数量": [12, 12, 12, 1]})
        result = exclude_self_orders(frame)
        self.assertEqual(result["订单编号"].tolist(), ["ID:normal"])
        self.assertEqual(len(frame), 4)

    def test_multiple_item_rows_and_missing_key(self):
        key = next(iter(SELF_ORDERS))
        self.assertTrue(exclude_self_orders(pd.DataFrame({"订单编号": [key, key]})).empty)
        with self.assertRaises(ValueError):
            exclude_self_orders(pd.DataFrame({"订单编号": [None]}))


if __name__ == "__main__":
    unittest.main()
