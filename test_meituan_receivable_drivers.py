import unittest
from decimal import Decimal as D

import pandas as pd

from check_meituan_receivable_drivers import COMPONENTS, summarize_receivable


class ReceivableTests(unittest.TestCase):
    def data(self):
        row = dict.fromkeys(COMPONENTS, "0")
        row.update({"账单日期": pd.Timestamp("2026-08-14"), "交易类型": "外卖订单",
                    "订单编号": "ID:1", "商品总价": "40", "打包费": "-",
                    "商家对顾客的活动补贴": "-15", "佣金(实付)": "-2",
                    "配送服务费(含补贴)": "-3", "商家应收款": "20"})
        return pd.DataFrame([row])

    def test_identity_and_daily_denominator(self):
        result, audit = summarize_receivable(self.data(), "2026-08-14", "2026-08-20", 2)
        self.assertEqual(sum(result["每单金额"]), D(10))
        self.assertEqual(audit["分项差额"], 0)
        self.assertEqual(audit["账单外卖订单数"], 1)

    def test_invalid_inputs(self):
        data = self.data()
        for frame, count in [(data, 0), (data, D("1.5")),
                             (pd.concat([data, data]), 2),
                             (data.assign(商品总价=None), 1),
                             (data.assign(商家应收款="21"), 1)]:
            with self.assertRaises(ValueError):
                summarize_receivable(frame, "2026-08-14", "2026-08-20", count)

    def test_exclude_independent_transactions(self):
        data = self.data()
        extra = data.assign(交易类型="赏金联盟服务费", 商家应收款="-10")
        _, audit = summarize_receivable(pd.concat([data, extra]), "2026-08-14", "2026-08-20", 1)
        self.assertEqual(audit["账单应收合计"], D(20))


if __name__ == "__main__":
    unittest.main()
