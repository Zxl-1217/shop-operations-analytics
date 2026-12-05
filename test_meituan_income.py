import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from shop_analytics.meituan import build_meituan_daily_income


class MeituanIncomeTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = self.root / "门店_按天.csv"
        self.supplement = self.root / "补充资料.xlsx"
        self.recharge = self.root / "充值.xlsx"
        pd.DataFrame({"日期": ["20260715", "20260716", "20260717"], "门店id": ["33128323"] * 3,
                      "营业收入": [100, 100, 100], "其它支出": [65, 5, 5],
                      "优惠前总额": [200] * 3, "补贴及支出": [100] * 3, "有效订单": [5] * 3}).to_csv(self.store, index=False, encoding="gb18030")
        pd.DataFrame({"日期": ["2026-07-15", "2026-07-16", "2026-07-17"],
                      "门店编码": ["33128323", "33128323", "1340420983"],
                      "推广工具或项目": ["点金推广", "点金推广", "斗金推广"],
                      "实际消耗金额": [10, 0, 20], "备注": [None] * 3}).to_excel(self.supplement, sheet_name="每日推广费用", startrow=3, index=False)
        pd.DataFrame({"充值日期": ["2026-07-15"] * 3 + ["2026-07-16"],
                      "充值金额": [20, 40, 50, 50],
                      "充值方式": ["外卖主账户余额", "外卖主账户余额", "支付宝", "微信支付"],
                      "充值后余额": [20, 60, 110, 160]}).to_excel(self.recharge, index=False)

    def build(self, files=None):
        return build_meituan_daily_income(files or [self.store], self.supplement, self.recharge)

    def test_topups_and_missing_promotion(self):
        result = self.build()
        self.assertEqual(result.loc[0, "主账户充值加回金额"], 60)
        self.assertEqual(result.loc[0, "扣推广后收入"], 150)
        self.assertEqual(result.loc[1, "扣推广后收入"], 100)
        self.assertTrue(pd.isna(result.loc[2, "扣推广后收入"]))
        self.assertEqual(result.loc[2, "收入检查"], "待核验")

    def test_duplicate_files(self):
        with self.assertRaisesRegex(ValueError, "重复日期"):
            self.build([self.store, self.store])

    def test_excessive_addback(self):
        data = pd.read_csv(self.store, encoding="gb18030")
        data.loc[0, "其它支出"] = 5
        data.to_csv(self.store, index=False, encoding="utf-8-sig")
        self.assertTrue(pd.isna(self.build().loc[0, "扣推广后收入"]))

    def test_invalid_promotion(self):
        data = pd.read_excel(self.supplement, header=3)
        data["实际消耗金额"] = data["实际消耗金额"].astype(float)
        data.loc[0, "实际消耗金额"] = float("inf")
        data.to_excel(self.supplement, sheet_name="每日推广费用", startrow=3, index=False)
        with self.assertRaisesRegex(ValueError, "非有限"):
            self.build()

    def test_missing_report_is_not_zero(self):
        data = pd.read_csv(self.store, encoding="gb18030")
        data["营业收入"] = data["营业收入"].astype(float)
        data.loc[0, "营业收入"] = float("nan")
        data.to_csv(self.store, index=False, encoding="gb18030")
        result = self.build()
        self.assertTrue(pd.isna(result.loc[0, "扣推广后收入"]))
        self.assertIn("门店报表数值缺失", result.loc[0, "收入问题"])

    def test_confirmed_september_closure(self):
        data = pd.read_csv(self.store, encoding="gb18030").iloc[:2].copy()
        data["日期"] = ["20260925", "20260926"]
        for col in ["营业收入", "其它支出", "优惠前总额", "补贴及支出", "有效订单"]:
            data[col] = float("nan")
        data.to_csv(self.store, index=False, encoding="gb18030")
        result = self.build()
        self.assertTrue(result["收入检查"].eq("通过").all())
        self.assertTrue(result["扣推广后收入"].eq(0).all())
        self.assertTrue(result["报表原始收入"].isna().all())
        data.loc[0, "有效订单"] = 1
        data.to_csv(self.store, index=False, encoding="gb18030")
        self.assertEqual(self.build().iloc[0]["收入检查"], "待核验")

    def historical_store(self, dates):
        data = pd.read_csv(self.store, encoding="gb18030")
        data["日期"] = dates
        data["有效订单"] = 0
        data["营业收入"] = data["营业收入"].astype(float)
        data["优惠前总额"] = data["优惠前总额"].astype(float)
        data.loc[1, "营业收入"] = 2.6
        data.loc[1, "优惠前总额"] = 102.6
        data.to_csv(self.store, index=False, encoding="gb18030")

    def test_historical_estimate_and_closed_days(self):
        self.historical_store(["20260601", "20260620", "20260621"])
        result = self.build()
        self.assertEqual(result["点金推广计入费用"].tolist(), [30, 0, 0])
        self.assertTrue(result["点金推广实际消耗"].isna().all())
        self.assertEqual(result.loc[0, "收入检查"], "按估算计算")
        self.assertEqual(result.loc[1, "扣推广后收入"], 2.6)
        self.assertEqual(result["主账户充值加回金额"].sum(), 0)
        self.assertTrue(result["充值处理依据"].str.contains("金额未知").all())

    def test_estimate_boundaries(self):
        self.historical_store(["20260531", "20260622", "20260623"])
        result = self.build()
        self.assertTrue(pd.isna(result.loc[0, "点金推广计入费用"]))
        self.assertEqual(result.loc[1, "点金推广计入费用"], 30)
        self.assertTrue(pd.isna(result.loc[2, "点金推广计入费用"]))

    def test_actual_record_overrides_estimate(self):
        self.historical_store(["20260601", "20260620", "20260621"])
        data = pd.read_excel(self.supplement, header=3)
        data.loc[0, "日期"] = "2026-06-01"
        data.to_excel(self.supplement, sheet_name="每日推广费用", startrow=3, index=False)
        result = self.build()
        self.assertEqual(result.loc[0, "点金推广计入费用"], 10)
        self.assertFalse(result.loc[0, "是否推广估算"])

    def test_closed_conflicting_orders(self):
        self.historical_store(["20260601", "20260620", "20260621"])
        data = pd.read_csv(self.store, encoding="gb18030")
        data.loc[1, "有效订单"] = 1
        data.to_csv(self.store, index=False, encoding="gb18030")
        result = self.build()
        self.assertEqual(result.loc[1, "收入检查"], "待核验")
        self.assertTrue(pd.isna(result.loc[1, "扣推广后收入"]))

    def test_confirmed_zero_preserves_raw_missing_values(self):
        self.historical_store(["20260620", "20260621", "20260622"])
        data = pd.read_csv(self.store, encoding="gb18030")
        columns = ["营业收入", "其它支出", "优惠前总额", "补贴及支出", "有效订单"]
        data[columns] = data[columns].astype(float)
        data.loc[[1, 2], columns] = float("nan")
        data.to_csv(self.store, index=False, encoding="gb18030")
        result = self.build()
        self.assertTrue(pd.isna(result.loc[1, "报表原始收入"]))
        self.assertEqual(result.loc[1, "充值还原后收入"], 0)
        self.assertEqual(result.loc[1, "扣推广后收入"], 0)
        self.assertEqual(result.loc[1, "收入检查"], "通过")
        self.assertIn("用户确认", result.loc[1, "收入处理依据"])
        self.assertEqual(result.loc[2, "收入检查"], "待核验")
        self.assertTrue(pd.isna(result.loc[2, "扣推广后收入"]))

    def test_confirmed_zero_conflicting_report_not_overwritten(self):
        self.historical_store(["20260619", "20260620", "20260621"])
        result = self.build()
        self.assertEqual(result.loc[2, "报表原始收入"], 100)
        self.assertEqual(result.loc[2, "收入检查"], "待核验")
        self.assertIn("零收支口径冲突", result.loc[2, "收入问题"])
        self.assertTrue(pd.isna(result.loc[2, "扣推广后收入"]))


if __name__ == "__main__":
    unittest.main()
