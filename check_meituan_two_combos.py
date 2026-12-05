"""两款双拼单条单份订单的优惠及账单对照，不推算变更优惠后的销量。"""
from decimal import Decimal as D
import pandas as pd
from check_meituan_september_choices import main as read_choices, ROOT, markdown_table, calculation_signature, normalize_transactions
from check_meituan_september_discounts import discount_parts
from check_meituan_september_coupon_tiers import reconstruct
from shop_analytics.jd import decimal_amount

TARGETS = ['猪排+番茄牛肉双拼饭','鳗鱼+肥牛双拼饭']


def checked_amount(value, name):
    """value为账单金额原值；name为字段名。仅打包费允许'-'代表0，其他空值报错。"""
    if name == '打包费' and value == '-':
        return D(0)
    amount = decimal_amount(value)
    if amount is None:
        raise ValueError(f'{name}金额缺失')
    return amount


def contribution_bridge(left, right):
    """left/right为两笔订单字典或Series，金额均为Decimal元。
    全部必需字段：账单优惠前基数、账单商家优惠、佣金支出、配送支出、
    其他主账调整、附加净额、成本、贡献。返回后单减前单的7项贡献变化和合计。
    仅描述账面差异，不假设两笔顾客、配送距离或优惠资格相同。
    """
    signs = {'账单优惠前基数':1,'账单商家优惠':-1,'佣金支出':-1,'配送支出':-1,
             '其他主账调整':1,'附加净额':1,'成本':-1}
    changes = {c:(right[c]-left[c])*sign for c,sign in signs.items()}
    total = sum(changes.values(),D(0))
    if abs(total-(right['贡献']-left['贡献'])) > D('.01'):
        raise ValueError('贡献差异未对平')
    return {**changes,'贡献变化合计':total}


def main():
    """无参数。使用9月单条单份证据、原始订单和结算流水，输出两款组合独立报告。
    不将混单分摊给单品，不更改成本、余额、菜单或优惠。"""
    signature = calculation_signature()
    _, _, evidence = read_choices()
    sample = evidence.loc[evidence['商品组'].eq('固定组合双拼') & evidence['实际组合'].isin(TARGETS)].copy()
    raw = pd.concat([pd.read_csv(p,encoding='gb18030',dtype=str) for p in
        (ROOT/'源数据报表/2026-09/订单报表/美团外卖').glob('*.csv')],ignore_index=True)
    if raw['订单编号'].duplicated().any():
        raise ValueError('原始订单重复')
    raw = raw.set_index('订单编号')
    frames = []
    for path in (ROOT/'源数据报表/2026-09/门店订单明细').glob('*.xlsx'):
        if path.name.startswith('~$'):
            continue
        frame = pd.read_excel(path,sheet_name='订单明细',dtype=str)
        frame['来源文件'],frame['来源行'] = str(path),range(2,len(frame)+2)
        frames.append(frame)
    ledger = normalize_transactions(pd.concat(frames,ignore_index=True))
    primary = ledger.loc[ledger['交易类型'].eq('外卖订单')].set_index('订单编号')
    if primary.index.duplicated().any():
        raise ValueError('主账单重复')
    records = []
    for _,row in sample.iterrows():
        key = row['订单编号']
        bill,order = primary.loc[key],raw.loc[key]
        amount = lambda c:checked_amount(bill[c],c)
        if abs(row['成本下限']-row['成本上限']) > D('.00001'):
            raise ValueError('具体组合成本不是确定值')
        parts = discount_parts(order['活动信息'])
        discounts = {c:sum((p['商家承担'] for p in parts if p['类别']==c and p['商家承担'] is not None),D(0))
                     for c in ['商品优惠','红包','新客优惠','商家券','满减','配送优惠','其他']}
        tier = reconstruct(order)
        extras = ledger.loc[ledger['订单编号'].eq(key)&ledger['交易类型'].ne('外卖订单')].groupby('交易类型')['商家应收款'].sum()
        record = {'订单编号':key,'日期':row['经营归属日期'],'标准组合':row['实际组合'],
            '平台名称':row['商品名称'],'商品原文':order['商品信息'],'顾客实付':row['顾客整单实付'],
            '账单商品总价':amount('商品总价'),'账单打包费':amount('打包费'),
            '账单优惠前基数':amount('商品总价')+amount('打包费'),
            '账单商家优惠':-amount('商家对顾客的活动补贴'),'佣金支出':-amount('佣金(实付)'),
            '配送支出':-amount('配送服务费(含补贴)'),
            '其他主账调整':amount('公益捐款')+amount('用户支付配送费'),
            '附加净额':row['关联附加净额'],'成本':row['成本下限'],'贡献':row['已知贡献下限'],
            '净应收':row['已知净应收'],**discounts,'券核对':tier['核对状态'],
            '券前价':tier.get('券前价'),'基础补贴上限':tier.get('基础上限'),
            '附加明细':'；'.join(f'{name}:{v}' for name,v in extras.items()),'活动原文':order['活动信息']}
        expected = record['账单优惠前基数']-record['账单商家优惠']-record['佣金支出']-record['配送支出']+record['其他主账调整']+record['附加净额']
        if abs(expected-record['净应收']) > D('.01') or abs(sum(discounts.values(),D(0))-record['账单商家优惠']) > D('.01'):
            raise ValueError(f'{key}优惠或主账单未对平')
        records.append(record)
    detail = pd.DataFrame(records).sort_values(['标准组合','日期'])
    pairs = [('猪排+番茄牛肉双拼饭','ID:2202284561509538029','ID:2902300473928518192'),
             ('鳗鱼+肥牛双拼饭','ID:2802303261762538903','ID:2602321851873040466')]
    index = detail.set_index('订单编号')
    bridges = pd.DataFrame([{'标准组合':name,'前单':a,'后单':b,**contribution_bridge(index.loc[a],index.loc[b])} for name,a,b in pairs])
    concise = ['日期','标准组合','平台名称','账单商品总价','账单打包费','商品优惠','红包','新客优惠',
               '商家券','配送优惠','佣金支出','配送支出','附加净额','成本','贡献','券前价','基础补贴上限']
    lines = ['# 美团两款双拼的优惠与贡献核对','',
        '范围：9月固定组合双拼的单条单份订单，不包含自选套餐或混合购物篮。样本有限，贡献未扣日级推广、代运营和共同费用。',
        '商品原文单价是订单现价；账单商品总价为账单所用商品金额，不直接当作顾客看到的现价。打包费是收费，不是包装成本。', '',
        '## 逐单比较',*markdown_table(detail[concise]),'',
        '## 同款账面贡献差异',*markdown_table(bridges),'',
        '变化数均为后单减前单对贡献的影响；正值增加贡献，负值减少贡献。各项合计与实际贡献变化相等，不是取消活动后可实现收益。', '',
        '## 完整证据',*markdown_table(detail),'',
        '## 分析边界',
        '- 同款样本的顾客、券资格、配送条件不同，账面差异不能当成调价因果效果。',
        '- 商家优惠已包含在账单应收中，不能再次从净应收扣除；平台补贴也不再加一次。',
        '- 不根据神券基础上限强行认定实际商家承担应等于上限加2元。',
        '- 不删除真实账单扣款，暂不研究流量助手影响，不改变原菜单价格和优惠。']
    if signature != calculation_signature():
        raise ValueError('输入在计算中变化')
    path = ROOT/'学习输出/美团两款双拼优惠与贡献核对.md'
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(detail[concise].to_string(index=False))
    print(bridges.to_string(index=False))
    print(path)
    return detail,bridges


if __name__ == '__main__':
    main()
