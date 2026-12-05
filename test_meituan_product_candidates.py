from decimal import Decimal as D
import pandas as pd
from check_meituan_product_candidates import money_summary


def test_money_summary():
    columns = ['顾客整单实付','已知净应收','成本下限','成本上限','已知贡献下限','已知贡献上限']
    empty = pd.DataFrame(columns=columns)
    assert money_summary(empty)['平均已知贡献下限'] is None
    sample = pd.DataFrame([[D(v) for v in row] for row in
                           [('20','12','8','10','2','4'),('22','14','9','9','5','5')]], columns=columns)
    result = money_summary(sample)
    assert result['平均已知贡献下限'] == D('3.5')
    assert result['平均已知贡献上限'] == D('4.5')
    assert result['至多3元笔数'] == 0
    assert result['超过3元笔数'] == 1


if __name__ == '__main__':
    test_money_summary()
    print('1 test passed')
