"""同店汇总完整性、平台身份及金额区间测试。"""

from decimal import Decimal
import unittest
from unittest.mock import patch

import pandas as pd

from check_same_store_balance import STORES, summarize_same_store, read_taobao


class SameStoreTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame([{"平台": platform, "平台门店编号": store,
                                   "月份": "2026-07", "数据天数": 31, "应有天数": 31,
                                   "余额下限": Decimal(10), "余额上限": Decimal(20),
                                   "可汇总": True, "推广估算天数": 0, "口径说明": "通过"}
                                  for platform, store in STORES.items()])

    def result(self):
        return summarize_same_store(self.data).iloc[0]

    def test_add_each_platform_once(self):
        row = self.result()
        self.assertEqual(row["同店余额下限"], Decimal(30))
        self.assertEqual(row["同店余额上限"], Decimal(60))

    def test_missing_platform_not_zero(self):
        self.data = self.data.iloc[:2]
        self.assertIsNone(self.result()["同店余额下限"])
        self.assertIn("京东外卖缺少", self.result()["问题说明"])

    def test_incomplete_or_invalid_row(self):
        for field, value in [("数据天数", 22), ("可汇总", False), ("可汇总", pd.NA), ("余额上限", None), ("余额上限", float("inf")), ("余额上限", Decimal(5))]:
            with self.subTest(field=field, value=value):
                copy = self.data.copy()
                copy[field] = copy[field].astype(object)
                copy.loc[0, field] = value
                self.assertIsNone(summarize_same_store(copy).iloc[0]["同店余额下限"])

    def test_duplicate_rejected(self):
        self.data = pd.concat([self.data, self.data.iloc[:1]])
        with self.assertRaises(ValueError):
            self.result()

    def test_other_store_rejected(self):
        self.data.loc[0, "平台门店编号"] = "unknown"
        with self.assertRaises(ValueError):
            self.result()

    def test_negative_balance_is_valid(self):
        self.data.loc[0, ["余额下限", "余额上限"]] = [Decimal(-50), Decimal(-30)]
        self.assertEqual(self.result()["同店余额下限"], Decimal(-30))
        self.assertEqual(self.result()["同店余额上限"], Decimal(10))

    def test_estimate_status_preserved(self):
        self.data.loc[1, "推广估算天数"] = 20
        self.assertEqual(self.result()["汇总检查"], "通过（含推广估算）")

    def test_wholly_missing_month_visible(self):
        later = self.data.copy()
        later["月份"] = "2026-09"
        later["数据天数"] = later["应有天数"] = 30
        combined = summarize_same_store(pd.concat([self.data, later]))
        self.assertEqual(combined["月份"].tolist(), ["2026-07", "2026-08", "2026-09"])
        self.assertIsNone(combined.iloc[1]["同店余额下限"])

    def test_stale_snapshot_rejected_before_reading_csv(self):
        with patch("check_same_store_balance.json.loads", return_value={"inputs": {"old": "old"}, "output_hash": "old"}), patch("check_same_store_balance.input_signature", return_value={"new": "new"}), patch("check_same_store_balance.pd.read_csv") as read:
            with self.assertRaisesRegex(ValueError, "快照已失效"):
                read_taobao()
            read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
