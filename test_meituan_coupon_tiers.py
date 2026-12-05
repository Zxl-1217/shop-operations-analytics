from decimal import Decimal as D
from check_meituan_september_coupon_tiers import base_cap, reconstruct


def test_boundaries():
    assert base_cap(D('19.99')) == 5
    assert base_cap(D(20)) == 6
    assert base_cap(D(38)) == 11
    assert base_cap(D(128)) == 22


def test_reconstruction():
    row = {'神券订单':'是','商品信息':'饭,单价40.0*数量1','包装费':'1','配送费':'4',
           '订单实付':'22','活动信息':'购买饭原价45元现价40元[商家承担:5元]/门店新客立减2元[商家承担:2元]/减配送费3元[商家承担:3元]/用户使用了支付红包减18元[美团承担:5元, 商家承担:13元]'}
    result = reconstruct(row)
    assert result['券前价'] == 39
    assert result['含追补上限'] == 13
    assert result['平台上限'] == 12
    assert result['核对状态'] == '金额对平且未超上限'
    row['订单实付'] = '23'
    assert reconstruct(row)['核对状态'] == '待核验：实付不平'
    row['活动信息'] += '/商品折扣券'
    assert reconstruct(row)['核对状态'] == '待核验：折扣券或减配追补'


if __name__ == '__main__':
    test_boundaries()
    test_reconstruction()
    print('2 tests passed')
