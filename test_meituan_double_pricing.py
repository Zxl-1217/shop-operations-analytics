import unittest
from decimal import Decimal as D
from check_meituan_double_pricing import price_scenarios


class PriceTests(unittest.TestCase):
    def test_break_even_and_round_up(self):
        result = price_scenarios([D(3), D(5)], D('19.9'), [D('19.9'), D('18.9')])
        self.assertEqual(result.iloc[1]['情景平均贡献'], D(3))
        self.assertEqual(result.iloc[1]['保住原贡献最少订单数'], 3)
        self.assertEqual(result.iloc[0]['保住原贡献最少订单数'], 2)

    def test_nonpositive_mean_and_negative_tail(self):
        result = price_scenarios([D('0.5'), D('1.5')], D('19.9'), [D('18.9')]).iloc[0]
        self.assertIsNone(result['保住原贡献理论增幅'])
        self.assertEqual(result['负贡献订单数'], 1)

    def test_bad_values(self):
        for values, price in [([], D(19)), ([None], D(19)), ([D(3)], D(20))]:
            with self.assertRaises(ValueError):
                price_scenarios(values, D('19.9'), [price])


if __name__ == '__main__':
    unittest.main()
