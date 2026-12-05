import unittest
from decimal import Decimal as D

import pandas as pd

from shop_analytics.meituan_exclusions import CONFIRMED_SELF_ORDERS, exclusion_reasons
from shop_analytics.meituan_self_orders import reconcile_self_orders, apply_self_adjustments


class SelfAdjustmentTests(unittest.TestCase):
    def ledger(self):
        rows = []
        for key in sorted(CONFIRMED_SELF_ORDERS):
            row = {"订单编号": key, "账单日期": pd.Timestamp("2026-08-21"),
                   "交易类型": "外卖订单", "商家应收款": D(95), "用户线上支付金额": D(100),
                   "用户线下支付金额": D(0), "佣金(实付)": D(-5), "配送服务费(含补贴)": D(0)}
            rows.extend([row, {**row, "交易类型": "保险", "商家应收款": D("-0.1")}])
        return pd.DataFrame(rows)

    def test_cash_and_cost_rules(self):
        adjustment = reconcile_self_orders(self.ledger())
        self.assertEqual(adjustment.iloc[0]["自刷直接费用"], D("15.3"))
        daily = pd.DataFrame([{"日期": pd.Timestamp("2026-08-21"), "有效订单": 3,
                               "充值还原后收入": D("284.7"), "余额下限": D("284.7"), "余额上限": D("284.7")}])
        result = apply_self_adjustments(daily, adjustment)
        self.assertEqual(result.iloc[0]["余额下限"], D("-15.3"))
        self.assertEqual(result.iloc[0]["真实有效订单"], 0)
        with self.assertRaises(ValueError):
            apply_self_adjustments(result, adjustment)
        reasons = exclusion_reasons(pd.DataFrame({"订单编号": list(CONFIRMED_SELF_ORDERS), "订单状态": ["已完成"]*3}))
        self.assertTrue(reasons.ne("").all())

    def test_reject_missing_or_unreconciled(self):
        for data in [self.ledger().iloc[2:], self.ledger().assign(用户线上支付金额=99)]:
            with self.assertRaises(ValueError):
                reconcile_self_orders(data)


if __name__ == "__main__":
    unittest.main()
