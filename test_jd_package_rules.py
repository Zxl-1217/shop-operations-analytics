"""京东取消订单白名单及候选区间回归测试。"""

import unittest
from decimal import Decimal
import pandas as pd

from check_jd_package_rules import (
    CONFIRMED_CANCELLED, PAIR_OPTIONS, TOKENS, REPEATED, MAINS, SNACKS,
    DRINKS, candidate_pair, classify_orders, build_trial_options,
)
from check_meituan_item_rules import pair_candidates


class JdRulesTests(unittest.TestCase):
    def costs(self):
        names = set(REPEATED.values()) | set(MAINS.values()) | set(SNACKS.values()) | set(DRINKS)
        names.update(["鸡肉脆骨丸1串", "（单人餐）招牌鳗鱼饭+小串+小吃+饮料", "（单人餐）招牌猪排饭+小串+小吃+饮料", "【超值自选】双人餐"])
        for option in PAIR_OPTIONS:
            a, b = option.split("+")
            if a != b:
                key = tuple(sorted([TOKENS[a], TOKENS[b]]))
                if key not in pair_candidates(names):
                    names.add("+".join(key))
        return pd.DataFrame([{"商品或耗材名称": name, "成本计费单位": "每份商品", "食材单位成本": 1, "包装耗材单位成本": 2, "成本生效日期": "2026-05-01", "成本结束日期": None} for name in names])

    def trial(self, costs):
        return build_trial_options(costs, pd.Timestamp("2026-06-01"), pd.Timestamp("2026-08-31"))

    def test_exact_whitelist(self):
        self.assertEqual(len(PAIR_OPTIONS), 58)
        self.assertEqual(len({tuple(sorted(p.split("+"))) for p in PAIR_OPTIONS}), 58)
        with self.assertRaises(ValueError):
            candidate_pair("咖喱鸡肉+咖喱牛肉", self.costs()["商品或耗材名称"].tolist())

    def test_repeat_candidate_is_one_rice(self):
        self.assertEqual(candidate_pair("厚切猪排+厚切猪排", ["香酥厚切猪排饭"]), "香酥厚切猪排饭")

    def test_future_missing_finish_not_auto_cancelled(self):
        data = pd.DataFrame({"订单编号": [next(iter(CONFIRMED_CANCELLED)), "new"], "完成时间": [None, None]})
        self.assertEqual(classify_orders(data)["订单核对状态"].tolist(), ["已确认取消", "待核验"])

    def test_cancelled_conflict(self):
        data = pd.DataFrame({"订单编号": [next(iter(CONFIRMED_CANCELLED))], "完成时间": ["2026-06-01 12:00:00"]})
        with self.assertRaises(ValueError):
            classify_orders(data)

    def test_confirmed_september_preorder(self):
        data = pd.DataFrame({"订单编号": ["3621417008767950"], "日期": ["2026-09-14"],
                             "完成时间": ["2026-09-15 11:37:36"]})
        row = classify_orders(data).iloc[0]
        self.assertEqual(row["原报表日期"], "2026-09-14")
        self.assertEqual(row["日期"], pd.Timestamp("2026-09-15"))
        self.assertEqual(data.iloc[0]["日期"], "2026-09-14")
        data.loc[0, "完成时间"] = "2026-09-16"
        with self.assertRaises(ValueError):
            classify_orders(data)

    def test_combination_counts_and_packaging(self):
        result = self.trial(self.costs())
        self.assertEqual(result.groupby("套餐").size().to_dict(), {"单人自选双拼": 58, "鳗鱼单人套餐": 9, "猪排单人套餐": 9, "超值双人餐": 36})
        single = result.loc[result["套餐"].eq("鳗鱼单人套餐")].iloc[0]
        self.assertEqual(single["食材成本"], Decimal(4))
        self.assertEqual(single["包装成本"], Decimal(6))
        double = result.loc[result["套餐"].eq("超值双人餐")].iloc[0]
        self.assertEqual(double["试算合计"], Decimal(4))

    def test_missing_cost_rejected(self):
        costs = self.costs()
        costs.loc[costs["商品或耗材名称"].eq("可口可乐"), "食材单位成本"] = None
        with self.assertRaises(ValueError):
            self.trial(costs)

    def test_expired_cost_rejected(self):
        costs = self.costs()
        costs["成本结束日期"] = "2026-07-01"
        with self.assertRaises(ValueError):
            self.trial(costs)


if __name__ == "__main__":
    unittest.main()
