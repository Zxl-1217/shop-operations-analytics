import unittest
from decimal import Decimal as D
import pandas as pd
from check_meituan_delivery_discount import parse_discount, audit_orders


class DiscountTests(unittest.TestCase):
    def test_scoped_amount_and_missing(self):
        parsed = parse_discount("满减[商家承担:20元]/减配送费3元[商家承担:2.5元]")
        self.assertEqual(parsed[:2], (D(3), D('2.5')))
        self.assertIsNone(parse_discount("没有活动")[0])
        self.assertEqual(parse_discount("减配送费3元[商家承担:3元]/减配送费3元[商家承担:3元]")[3], "格式或重复记录待核验")

    def test_exact_boundary(self):
        data = pd.DataFrame([{"订单编号": str(i), "订单状态": "已完成", "下单时间": date,
                              "订单实付": "20", "活动信息": f"减配送费{amount}元[商家承担:2.5元]"}
                             for i, (date, amount) in enumerate([
                                 ("2026-08-18 16:39:19", 3), ("2026-08-18 16:39:20", 3.5),
                                 ("2026-08-25 14:55:27", 3.5), ("2026-08-25 14:55:28", 3),
                                 ("2026-08-25 14:58:17", 3), ("2026-08-25 16:05:34", 3)])])
        self.assertTrue(audit_orders(data)["规则检查"].eq("符合确认规则").all())


if __name__ == "__main__":
    unittest.main()
