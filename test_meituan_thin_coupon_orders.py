from decimal import Decimal as D
import pandas as pd
from check_meituan_thin_coupon_orders import basket_group, observation_group


def test_groups():
    frame = pd.DataFrame([{'商品名称':'猪排饭','候选标准商品':'香酥厚切猪排饭','数量':1},
                          {'商品名称':'小吃','候选标准商品':'日式和风豆皮1片','数量':2}])
    assert basket_group(frame) == '单点猪排饭为主（含可能加购）'
    frame.loc[1,'候选标准商品'] = '鲜切蒲烧鳗鱼饭'
    assert basket_group(frame) == '多种主食混合'


def test_bands():
    assert observation_group(D(0),D(3)) == '确定0至3元'
    assert observation_group(D(-1),D(2)) == '区间跨线或负贡献'
    assert observation_group(D(2),D(4)) == '区间跨线或负贡献'
    assert observation_group(D(4),D(5)) == '确定超过3元'


if __name__ == '__main__':
    test_groups()
    test_bands()
    print('2 tests passed')
