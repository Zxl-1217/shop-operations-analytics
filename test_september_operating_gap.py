from decimal import Decimal as D
from check_september_operating_gap import static_orders

def test_static_orders():
    n,daily=static_orders(D(6),D(101),28)
    assert n==17 and daily==D(17)/28
    try:
        static_orders(D(0),D(101),28)
    except ValueError:
        pass
    else:
        raise AssertionError('零贡献不能计算保本单量')

if __name__=='__main__':
    test_static_orders()
    print('1 test passed')
