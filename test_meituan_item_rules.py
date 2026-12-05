import unittest

from check_meituan_item_rules import pair_candidates, resolve_double


class DoubleRulesTests(unittest.TestCase):
    def test_order_invariant(self):
        candidates = pair_candidates(["猪排+烤肉双拼饭"])
        for options in ["厚切猪排,日式烤肉", "日式烤肉,厚切猪排"]:
            self.assertEqual(resolve_double(options, candidates), ("猪排+烤肉双拼饭", ""))

    def test_same_choice_is_single_rice(self):
        self.assertEqual(resolve_double("厚切猪排,厚切猪排", {}), ("香酥厚切猪排饭", ""))

    def test_confirmed_curry_pairs_both_orders(self):
        for choice, standard in [("厚切猪排", "咖喱猪排饭"), ("日式烤肉", "咖喱烤肉饭"), ("蒲烧鳗鱼", "咖喱鳗鱼饭")]:
            for options in [f"{choice},咖喱土豆", f"咖喱土豆,{choice}"]:
                with self.subTest(options=options):
                    self.assertEqual(resolve_double(options, {}), (standard, ""))

    def test_other_curry_pair_not_guessed(self):
        self.assertTrue(resolve_double("照烧鸡肉,咖喱土豆", {})[1])

    def test_ambiguous_pair(self):
        candidates = pair_candidates(["鳕鱼+天妇罗虾", "天妇罗虾+鳕鱼"])
        self.assertTrue(resolve_double("酥香鳕鱼,天妇罗虾", candidates)[1])

    def test_unrecognized_or_missing_choice(self):
        for options in ["", "厚切猪排", "厚切猪排,未知主食", "厚切猪排,日式烤肉,天妇罗虾"]:
            self.assertTrue(resolve_double(options, {})[1])


if __name__ == '__main__':
    unittest.main()
