import unittest
from decimal import Decimal
import pandas as pd
from check_meituan_order_costs import summarize_orders, reconcile_counts, assign_business_dates
from shop_analytics.meituan_exclusions import exclusion_reasons, CONFIRMED_UNPREPARED


class OrderCostTests(unittest.TestCase):
    def test_excludes_confirmed_and_cancelled_only(self):
        data = pd.DataFrame({"订单编号": [*sorted(CONFIRMED_UNPREPARED), "new_cancelled", "new_refund"],
                             "订单状态": ["已完成"] * 7 + ["已取消", "已完成"]})
        reasons = exclusion_reasons(data)
        self.assertEqual(reasons.ne("").sum(), 8)
        self.assertEqual(reasons.iloc[-1], "")

    def test_confirmed_refund_excluded_from_costs(self):
        items, orders = self.fixture()
        number = sorted(CONFIRMED_UNPREPARED)[0]
        items["订单编号"] = number
        orders["订单编号"] = number
        self.assertTrue(summarize_orders(items, orders).empty)

    def test_confirmed_date_keeps_raw_fields(self):
        data = pd.DataFrame([{"门店id":"33128323", "订单编号":"ID:4102193813925073935", "日期":"20260702", "订单状态":"已完成", "是否预订单":"否", "完成时间":"2026-07-03 12:25:08"}])
        result = assign_business_dates(data).iloc[0]
        self.assertEqual(result["经营归属日期"], pd.Timestamp("2026-07-03"))
        self.assertEqual(result["日期"], "20260702")
        self.assertEqual(result["是否预订单"], "否")
        data.loc[0,"订单编号"] = "ordinary"
        self.assertEqual(assign_business_dates(data).iloc[0]["经营归属日期"], pd.Timestamp("2026-07-02"))

    def test_confirmed_date_mismatch_rejected(self):
        data = pd.DataFrame([{"门店id":"33128323", "订单编号":"ID:4102193813925073935", "日期":"20260702", "订单状态":"已完成", "是否预订单":"否", "完成时间":"2026-07-04 12:25:08"}])
        with self.assertRaises(ValueError):
            assign_business_dates(data)

    def fixture(self):
        order = pd.DataFrame([{"订单编号":"x", "日期":"20260801", "订单状态":"已完成", "是否部分退款":"否", "是否全额退款":"否"}])
        item = {"日期":"20260801", "订单编号":"x", "订单状态":"已完成", "商品描述":"sample", "商品名称":"【超值自选】双人餐", "规格":"2人份", "选项原文":"", "数量":2, "单价":"50", "来源文件":"fixture", "条目序号":1, "核对状态":"缺选菜，保留已确认区间", "条目标准成本":None}
        fixed = {**item, "商品名称":"米饭", "条目序号":2, "核对状态":"明细标准成本可计算", "条目标准成本":Decimal("2.50")}
        return pd.DataFrame([item, fixed]), order

    def test_combines_without_multiplying_fixed_twice(self):
        items, orders = self.fixture()
        result = summarize_orders(items, orders).iloc[0]
        self.assertEqual(result["订单成本下限"], Decimal("27.7420"))
        self.assertEqual(result["订单成本上限"], Decimal("42.8660"))

    def test_refund_blocks(self):
        items, orders = self.fixture()
        orders.loc[0,"是否部分退款"] = "是"
        self.assertTrue(pd.isna(summarize_orders(items,orders).iloc[0]["订单成本下限"]))

    def test_missing_items_blocks(self):
        items, orders = self.fixture()
        self.assertIn("缺商品条目", summarize_orders(items.iloc[:0],orders).iloc[0]["订单成本检查"])

    def test_unknown_cost_blocks(self):
        items, orders = self.fixture()
        items.loc[1,"核对状态"] = "待确认"
        self.assertTrue(pd.isna(summarize_orders(items,orders).iloc[0]["订单成本下限"]))

    def test_outer_dates_and_confirmed_zero(self):
        daily = pd.DataFrame({"日期":pd.to_datetime(["20260621","20260801"]),"有效订单":[float('nan'),2],"收入处理依据":["用户确认零收支","按原始报表"]})
        raw = pd.DataFrame({"日期":["20260801","20260901"],"订单状态":["已完成","已完成"]})
        result = reconcile_counts(daily,raw)
        self.assertEqual(result["数量检查"].tolist(), ["零单一致","待核验：数量不一致或字段缺失","待补门店日报"])
        self.assertTrue(pd.isna(result.iloc[-1]["有效订单"]))


if __name__ == '__main__':
    unittest.main()
