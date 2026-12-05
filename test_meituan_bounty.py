import unittest
from decimal import Decimal as D
import pandas as pd
from check_meituan_bounty import summarize_cohorts, identify_plan


class BountyTests(unittest.TestCase):
    def test_plan_identification(self):
        self.assertEqual(identify_plan('17','0','-8.50'), '限时爆单50%')
        self.assertEqual(identify_plan('14.10','0','-0.85'), '常规推广6%')
        self.assertEqual(identify_plan('20','5','-1.50'), '常规推广6%')
        self.assertEqual(identify_plan('25','0','-1.20'), '待核验')
        self.assertEqual(identify_plan('25','0','1.50'), '待核验')
        self.assertEqual(identify_plan(None,'0','-1'), '待核验')

    def sample(self):
        return pd.DataFrame([
            ["a","2026-07",1,-8,7,10,12],
            ["b","2026-07",2,0,15,10,12],
            ["c","2026-07",0,0,15,10,12],
        ],columns=["订单编号","月份","联盟交易笔数","联盟交易净额","订单关联净应收","成本下限","成本上限"])

    def test_refunded_orders_still_in_cohort(self):
        result = summarize_cohorts(self.sample()).set_index("订单组")
        row = result.loc["有赏金联盟记录"]
        self.assertEqual(row["订单数"],2)
        self.assertEqual(row["联盟净费用"],8)
        self.assertEqual(row["每单贡献下限"],D(-1))
        self.assertEqual(row["明确负贡献比例"],D('.5'))
        self.assertEqual(row["账面扣联盟后转负单数"],1)

    def test_interval_and_zero(self):
        data = self.sample().iloc[:1].copy()
        data["订单关联净应收"] = 11
        row = summarize_cohorts(data).iloc[0]
        self.assertEqual(row["明确负贡献单数"],0)
        self.assertEqual(row["跨零区间单数"],1)
        data["订单关联净应收"] = 12
        self.assertEqual(summarize_cohorts(data).iloc[0]["跨零区间单数"],0)

    def test_invalid(self):
        for field, value in [("联盟交易笔数",0),("成本下限",13),("订单关联净应收",None)]:
            data = self.sample().astype(object)
            data.loc[0,field] = value
            with self.assertRaises(ValueError):
                summarize_cohorts(data)
        with self.assertRaises(ValueError):
            summarize_cohorts(pd.concat([self.sample(),self.sample()]))


if __name__ == "__main__":
    unittest.main()
