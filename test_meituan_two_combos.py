from decimal import Decimal as D
from check_meituan_two_combos import contribution_bridge, checked_amount


def test_bridge():
    left = {c:D(v) for c,v in {'账单优惠前基数':'33','账单商家优惠':'15','佣金支出':'1',
        '配送支出':'3','其他主账调整':'0','附加净额':'-1','成本':'9','贡献':'4'}.items()}
    right = {**left,'账单商家优惠':D(18),'附加净额':D('-.1'),'贡献':D('1.9')}
    assert contribution_bridge(left,right)['贡献变化合计'] == D('-2.1')
    assert checked_amount('-','打包费') == 0
    try:
        checked_amount('-','佣金(实付)')
    except ValueError:
        pass
    else:
        raise AssertionError('不能将缺失佣金设为0')


if __name__ == '__main__':
    test_bridge()
    print('1 test passed')
