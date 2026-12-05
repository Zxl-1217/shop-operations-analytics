from decimal import Decimal as D
from check_meituan_september_discounts import discount_parts, contribution_band


def test_parts_keep_unknown_and_multiple():
    rows = discount_parts('红包减18元[美团承担:7元, 商家承担:11元]/减配送费3元[商家承担:3元]/未知券')
    assert [r['商家承担'] for r in rows] == [D(11), D(3), None]
    assert [r['类别'] for r in rows] == ['红包', '配送优惠', '其他']


def test_interval_bands():
    assert contribution_band(D(-2), D(-1)) == '明确负贡献'
    assert contribution_band(D(-2), D(2)) == '跨零待定'
    assert contribution_band(D(0), D(3)) == '非负且至多3元'
    assert contribution_band(D(2), D(4)) == '跨3元筛查线'
    assert contribution_band(D(4), D(5)) == '超过3元'
