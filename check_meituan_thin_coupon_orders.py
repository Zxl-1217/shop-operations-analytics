"""9月低贡献神券订单的商品、优惠和账单扣费拆解。"""
from decimal import Decimal as D
import pandas as pd
from check_meituan_september_discounts import main as read_contributions, discount_parts
from check_meituan_september_choices import ROOT, read_items, product_group, GROUPS
from check_meituan_september_choices import normalize_transactions, markdown_table, calculation_signature
from shop_analytics.jd import decimal_amount


def basket_group(items):
    """items：同一订单的商品条目DataFrame，完整所需字段为商品名称、候选标准商品、数量。
    名称为字符串，数量为销售份数。返回整单类别字符串，不分摊混合订单收入。
    同一种主食组可含多个口味；另购小吃仍留在该整单中。多种主食组单列。
    """
    groups = {product_group(r['商品名称'], r['候选标准商品']) for _, r in items.iterrows()}
    mains = groups.intersection(set(GROUPS) | {'双人餐'})
    if len(mains) == 1:
        return next(iter(mains))+'为主（含可能加购）'
    return '多种主食混合' if mains else '其他商品组合'


def observation_group(lo, hi):
    """lo/hi为Decimal整单贡献上下限；返回互斥样本组，3元仅是筛查线。"""
    if lo > hi:
        raise ValueError('贡献区间倒置')
    if lo >= 0 and hi <= 3:
        return '确定0至3元'
    if lo > 3:
        return '确定超过3元'
    return '区间跨线或负贡献'


def main():
    """无参数。读取9月完成订单、活动原文和关联账单，输出独立Markdown。
    返回逐单表：继承贡献表全部字段，并增加样本组、商品组合、顾客实付、佣金支出、
    配送支出、附加支出、扣平台费前剩余下限/上限、商品优惠、红包、新客优惠、
    商家券、满减、配送优惠、其他、另叠加优惠（新客+商家券+满减）、附加明细。
    金额单位元，支出按扣款为正，附加退款抵减支出；不是经营净利润。
    """
    signature = calculation_signature()
    contributions = read_contributions()
    items, raw = read_items(False)
    raw = raw.loc[raw['订单编号'].isin(contributions['订单编号']) & raw['神券订单'].eq('是')].set_index('订单编号')
    if raw.index.duplicated().any():
        raise ValueError('订单重复')
    frames = []
    for path in sorted((ROOT/'源数据报表/2026-09/门店订单明细').glob('*.xlsx')):
        if path.name.startswith('~$'):
            continue
        frame = pd.read_excel(path, sheet_name='订单明细', dtype=str)
        frame['来源文件'], frame['来源行'] = str(path), range(2, len(frame)+2)
        frames.append(frame)
    ledger = normalize_transactions(pd.concat(frames, ignore_index=True))
    primary = ledger.loc[ledger['交易类型'].eq('外卖订单')].set_index('订单编号')
    if primary.index.duplicated().any() or not set(raw.index).issubset(primary.index):
        raise ValueError('主账单覆盖异常')
    extras = ledger.loc[ledger['交易类型'].ne('外卖订单') & ledger['订单编号'].isin(raw.index)]
    records = []
    for _, row in contributions.loc[contributions['订单编号'].isin(raw.index)].iterrows():
        key = row['订单编号']
        bill = primary.loc[key]
        fees = [decimal_amount(bill[c]) for c in ['佣金(实付)', '配送服务费(含补贴)']]
        if any(v is None for v in fees):
            raise ValueError('账单费用缺失')
        commission, delivery = [-v for v in fees]
        amounts = {c:D(0) for c in ['商品优惠','红包','新客优惠','商家券','满减','配送优惠','其他']}
        for part in discount_parts(row['活动信息']):
            if part['商家承担'] is not None:
                amounts[part['类别']] += part['商家承担']
        transactions = extras.loc[extras['订单编号'].eq(key)].groupby('交易类型')['商家应收款'].sum()
        if abs(sum(transactions, D(0))-row['附加净额']) > D('.01'):
            raise ValueError('关联扣费不平')
        low, high = row['已知贡献下限'], row['已知贡献上限']
        records.append({**row.to_dict(), '样本组':observation_group(low,high),
            '商品组合':basket_group(items.loc[items['订单编号'].eq(key)]),
            '顾客实付':decimal_amount(raw.loc[key,'订单实付']), '佣金支出':commission, '配送支出':delivery,
            '附加支出':-row['附加净额'], '扣平台费前剩余下限':row['主应收']+commission+delivery-row['成本上限'],
            '扣平台费前剩余上限':row['主应收']+commission+delivery-row['成本下限'], **amounts,
            '另叠加优惠':amounts['新客优惠']+amounts['商家券']+amounts['满减'],
            '附加明细':'；'.join(f'{name}:{value}' for name,value in transactions.items())})
    result = pd.DataFrame(records)
    metrics = ['顾客实付','成本下限','成本上限','红包','另叠加优惠','配送优惠','佣金支出','配送支出','附加支出','已知贡献下限','已知贡献上限']
    comparison = pd.DataFrame([{'样本组':name,'订单数':len(part), **{f'平均{c}':sum(part[c],D(0))/D(len(part)) for c in metrics}}
                              for name,part in result.groupby('样本组')])
    baskets = pd.crosstab(result['商品组合'], result['样本组']).reset_index()
    thin = result.loc[result['样本组'].eq('确定0至3元')].sort_values('已知贡献下限')
    stacking = pd.DataFrame([{'优惠或费用':c,'出现订单':int(thin[c].gt(0).sum()),'金额合计':sum(thin[c],D(0))}
                            for c in ['红包','新客优惠','商家券','满减','配送优惠','佣金支出','配送支出','附加支出']])
    extra_summary = extras.loc[extras['订单编号'].isin(thin['订单编号'])].groupby('交易类型', as_index=False).agg(
        涉及订单=('订单编号','nunique'), 账单净额=('商家应收款','sum'))
    selected = ['订单编号','日期','商品组合','商品信息','顾客实付','红包','新客优惠','商家券','满减',
                '成本下限','成本上限','扣平台费前剩余下限','佣金支出','配送支出','主应收','附加支出','附加明细','已知贡献下限','活动信息']
    lines = ['# 美团9月低贡献神券订单拆解','',
        '贡献=主账单应收+关联附加净额-食材包装标准成本。未分摊点金、代运营及共同费用，3元只是筛查阈值。',
        '优惠已包含在账单应收中，不再扣一次。红包金额为原文明示商家承担，含追补；各费用可能重叠，不能把出现次数相加当订单数。', '',
        '## 全部神券订单对照',*markdown_table(comparison),'',
        '## 整单商品组合分布',*markdown_table(baskets),'',
        '为主指只有一种关注主食类别，可能另购小吃或多份主食，不代表单品利润。其他商品组合不是经过认证的纯小吃订单。', '',
        '## 低贡献订单的优惠和费用',*markdown_table(stacking),'',
        '## 低贡献订单关联流水',*markdown_table(extra_summary),'',
        '2026-10-04用户确认：“流量助手节省转入广告”不是点金账户充值，而是折扣设置中的流量助手减少顾客优惠后转入智能账户的金额，9月28日已关闭。按独立关联账单扣款展示，不加回为点金充值，不重复扣费；转入不等于已实际消耗，智能账户余额与退款仍未核验。本报告保持现有账单口径，不改写全店余额。', '',
        '## 低贡献逐单账面拆解',*markdown_table(thin[selected]),'',
        '扣平台费前剩余是将佣金、配送费从主账单中加回后再减成本的中间值；没有把商家优惠加回。附加明细保留账单带符号金额，附加支出列转换为扣款正数。', '',
        '## 全部神券订单证据',*markdown_table(result),'',
        '## 解释边界',
        '- 高低贡献样本的商品、数量、日期、配送距离可能不同，均值差异不是因果归因。',
        '- 新客、商家券、满减为可进一步核对设置的叠加项；不假定所有活动可以关闭，也不预测关闭后销量或利润。',
        '- 11笔特殊券或配送追补仍有档位解释限制，但实际账单收入和标准成本可继续用于贡献拆解。',
        '- 不以规则上限反推实际优惠，不向6月24日之前应用新阶梯规则，不改变全店余额。']
    if signature != calculation_signature():
        raise ValueError('计算期间输入变化')
    path = ROOT/'学习输出/美团9月低贡献神券订单拆解.md'
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(comparison.to_string(index=False))
    print(baskets.to_string(index=False))
    print(stacking.to_string(index=False))
    print(extra_summary.to_string(index=False))
    print(thin[['订单编号','商品组合','红包','另叠加优惠','配送支出','附加支出','已知贡献下限']].to_string(index=False))
    print(path)
    return result


if __name__ == '__main__':
    main()
