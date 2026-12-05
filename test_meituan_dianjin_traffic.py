import unittest
import pandas as pd
from check_meituan_dianjin_traffic import audit_traffic, summarize_traffic, OWN, PEER


class DianjinTests(unittest.TestCase):
    def data(self):
        data = pd.DataFrame({"日期": pd.date_range("2026-08-01", periods=31), "门店编码": "33128323", "推广工具或项目": "点金推广"})
        for cols in [OWN, PEER]:
            for col, value in zip(cols, [5, 100, 10, 10, 0.5]):
                data[col] = value
        return data

    def test_aggregate_and_mismatch(self):
        data = self.data()
        data.loc[0, "单次进店成本"] = 0.8
        clean, issues = audit_traffic(data)
        self.assertEqual(len(issues), 1)
        self.assertEqual(summarize_traffic(clean, "2026-08-01", "2026-08-31")["单次进店成本元"], 0.5)
        self.assertEqual(data.loc[0, "单次进店成本"], 0.8)

    def test_missing_duplicate_rejected(self):
        for data in [self.data().iloc[:30], pd.concat([self.data(), self.data().iloc[:1]]), self.data().assign(推广曝光量=None)]:
            with self.assertRaises(ValueError):
                audit_traffic(data)


if __name__ == "__main__":
    unittest.main()
