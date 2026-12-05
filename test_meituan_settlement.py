import unittest
from decimal import Decimal
import pandas as pd
from check_meituan_settlement import normalize_transactions, PARTS


class SettlementTests(unittest.TestCase):
    def sample(self):
        row = {key:"0" for key in PARTS}
        row.update({"门店id":"33128323", "订单号":"2202149110919432143", "账单日期":"2026-07-21",
                    "交易类型":"外卖订单", "交易描述":"外卖订单", "商家应收款":"15", "商品总价":"40",
                    "打包费":"-", "商家对顾客的活动补贴":"-20", "平台服务费(含佣金和配送服务费)":"-5",
                    "佣金(实付)":"-1", "配送服务费(含补贴)":"-4", "来源文件":"a.xlsx", "来源行":2})
        return pd.DataFrame([row])

    def test_signed_money_and_identifier(self):
        row = normalize_transactions(self.sample()).iloc[0]
        self.assertEqual(row["商家应收款"], Decimal(15))
        self.assertEqual(row["订单编号"], "ID:2202149110919432143")

    def test_same_order_multiple_transactions(self):
        data = self.sample()
        other = data.copy()
        other.loc[0,["交易类型","商家应收款","来源行"]] = ["保险","-0.1",3]
        result = normalize_transactions(pd.concat([data,other]))
        self.assertEqual(result["商家应收款"].sum(), Decimal("14.9"))

    def test_reject_duplicate_primary_and_bad_amount(self):
        data = self.sample()
        with self.assertRaises(ValueError):
            normalize_transactions(pd.concat([data,data.assign(来源行=3)]))
        with self.assertRaises(ValueError):
            normalize_transactions(data.assign(商家应收款="20"))
        with self.assertRaises(ValueError):
            normalize_transactions(data.assign(打包费=None))

    def test_no_id_stays_unallocated(self):
        data = self.sample().assign(订单号="-",交易类型="代运营服务",商家应收款="-25")
        self.assertIsNone(normalize_transactions(data).iloc[0]["订单编号"])
        with self.assertRaises(ValueError):
            normalize_transactions(self.sample().assign(订单号=2.202149110919432e18))


if __name__ == "__main__":
    unittest.main()
