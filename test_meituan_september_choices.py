import unittest
from decimal import Decimal as D
from check_meituan_september_choices import product_group, coupon_evidence


class ChoiceTests(unittest.TestCase):
    def test_package_not_single(self):
        self.assertEqual(product_group("(单人餐)招牌鳗鱼饭+小串+小吃+饮料", "鲜切蒲烧鳗鱼饭"), "鳗鱼套餐")
        self.assertEqual(product_group("鲜切蒲烧鳗鱼饭", "鲜切蒲烧鳗鱼饭"), "单点鳗鱼饭")
        self.assertEqual(product_group("蒲烧鳗鱼&日式猪排双拼饭", "鳗鱼+猪排双拼饭"), "固定组合双拼")

    def test_coupon_missing_not_zero(self):
        rows = coupon_evidence("减配送费3元[商家承担:3元]/用户使用了支付红包减13元[美团承担:2.0元, 商家承担:11.0元]/使用优惠券减2元")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["商家承担"], D(11))
        self.assertEqual(rows[0]["美团承担"], D(2))
        self.assertIsNone(rows[1]["商家承担"])
        self.assertIsNone(rows[1]["美团承担"])
        self.assertEqual(coupon_evidence(None), [])


if __name__ == "__main__":
    unittest.main()
