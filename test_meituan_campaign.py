import unittest
from decimal import Decimal
from check_meituan_campaign import find_activity, classify_price, TARGETS


class CampaignTests(unittest.TestCase):
    def test_extra_options_and_lower_base(self):
        name = "(单人餐)招牌鳗鱼饭+小串+小吃+饮料"
        for price, sale in [("45.8", "22.8"), ("48.3", "25.3")]:
            record = find_activity(f"购买{name}原价{price}元现价{sale}元[美团承担:5元, 商家承担:18元]", name)[0]
            note, issue = classify_price(record, name)
            self.assertIn("符合加价", note)
            self.assertEqual(issue, "")
        record = find_activity(f"购买{name}原价42元现价20.8元[美团承担:5元, 商家承担:16.2元]", name)[0]
        self.assertEqual(classify_price(record, name)[1], "")
        record["原价"] = Decimal("41")
        self.assertTrue(classify_price(record, name)[1])

    def test_eel_extra_does_not_require_same_discount(self):
        name = "(单人餐)招牌鳗鱼饭+小串+小吃+饮料"
        record = find_activity(f"购买{name}原价43.8元现价20.8元[美团承担:5元, 商家承担:18元]", name)[0]
        note, issue = classify_price(record, name)
        self.assertEqual(issue, "")
        self.assertIn("优惠机制未推断", note)
        record["现价"] = Decimal("21.8")
        self.assertTrue(classify_price(record, name)[1])

    def test_wrong_subsidy_and_package_identity(self):
        name = "【随心配双人餐】自选主食2份+小吃自选×3"
        self.assertNotIn("【超值自选】双人餐", TARGETS)
        record = find_activity(f"购买{name}原价60元现价32.9元[美团承担:7元, 商家承担:20.1元]", name)[0]
        self.assertEqual(classify_price(record, name)[1], "")
        record["平台承担"] = Decimal(8)
        self.assertTrue(classify_price(record, name)[1])

    def test_exact_name_and_multiple_activities(self):
        text = "购买测试套餐原价43.8元现价20.8元[美团承担:5.0元, 商家承担:18.0元]/减配送费3元[商家承担:3元]"
        found = find_activity(text, "测试套餐")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["商家承担"], Decimal("18"))
        self.assertEqual(find_activity(text, "套餐"), [])

    def test_coupon_zero_is_preserved(self):
        text = "商品折扣券购买(单人餐)饭+小吃原价40.0元现价0.0元[用户承担:19.9元, 美团承担:4.0元, 商家承担:16.1元]"
        found = find_activity(text, "(单人餐)饭+小吃")[0]
        self.assertEqual(found["现价"], 0)
        self.assertEqual(found["商家承担"], Decimal("16.1"))

    def test_missing_and_repeated(self):
        text = "购买饭原价20元现价18元[美团承担:2元]"
        self.assertIsNone(find_activity(text, "饭")[0]["商家承担"])
        self.assertEqual(len(find_activity(text + "/" + text, "饭")), 2)
        self.assertEqual(find_activity(None, "饭"), [])


if __name__ == "__main__":
    unittest.main()
