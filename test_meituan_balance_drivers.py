import unittest
from decimal import Decimal as D

import pandas as pd

from check_meituan_balance_drivers import decompose
from test_meituan_promotion_change import PeriodTests


class DriverTests(unittest.TestCase):
    def inputs(self):
        daily = PeriodTests().data().assign(报表原始收入=D(15), 主账户充值加回金额=D(5))
        ledger = pd.DataFrame([{"账单日期": day, "交易类型": kind, "商家应收款": amount}
            for day in daily["日期"] for kind, amount in [("外卖订单", D(22)),
                ("推广账户充值", D(-5)), ("赏金联盟服务费", D(-2))]])
        return daily, ledger

    def test_signed_reconciliation(self):
        daily, ledger = self.inputs()
        result, summary = decompose(daily, ledger, "2026-08-14", "2026-08-15")
        self.assertEqual(sum(result["每单影响下限"]), summary["每单余额下限"])
        indexed = result.set_index("项目")
        self.assertEqual(indexed.loc["账单：赏金联盟服务费", "期间影响下限"], D(-4))
        self.assertEqual(indexed.loc["主账户充值加回", "期间影响下限"], D(10))

    def test_bad_ledger_and_zero_orders(self):
        daily, ledger = self.inputs()
        for days, rows in [(daily, ledger.iloc[1:]),
                           (daily.assign(有效订单=0), ledger),
                           (daily, ledger.assign(商家应收款=None))]:
            with self.assertRaises(ValueError):
                decompose(days, rows, "2026-08-14", "2026-08-15")


if __name__ == "__main__":
    unittest.main()
