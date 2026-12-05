"""9月三类主食候选比较：销量覆盖全部订单，金额只看单条单份购物篮。"""
from decimal import Decimal as D
import pandas as pd
from check_meituan_september_choices import main as read_choices, read_items, ROOT
from check_meituan_september_choices import product_group, markdown_table, calculation_signature

TARGET = ['固定组合双拼', '超级自选双拼', '单点猪排饭']
PERIODS = [('9月全月','2026-09-01','2026-09-30',28),
           ('退出前','2026-09-01','2026-09-10',10),
           ('退出后调价前','2026-09-12','2026-09-24',13),
           ('调价后完整日','2026-09-28','2026-09-30',3)]


def money_summary(frame):
    """frame：单条单份订单金额DataFrame，所有必需字段为：顾客整单实付、已知净应收、
    成本下限、成本上限、已知贡献下限、已知贡献上限；每行为一个订单，金额Decimal元。
    返回样本数、各字段均值、贡献最低下限/最高上限、至多3元笔数、超过3元笔数。
    空表均值/极值为None，不填0；贡献区间不取中点，不分摊日级推广或期间费用。
    """
    n = len(frame)
    columns = ['顾客整单实付','已知净应收','成本下限','成本上限','已知贡献下限','已知贡献上限']
    return {'金额样本':n, **{f'平均{c}':sum(frame[c],D(0))/D(n) if n else None for c in columns},
            '最低贡献下限':min(frame['已知贡献下限']) if n else None,
            '最高贡献上限':max(frame['已知贡献上限']) if n else None,
            '至多3元笔数':int(frame['已知贡献上限'].le(3).sum()),
            '超过3元笔数':int(frame['已知贡献下限'].gt(3).sum())}


def main():
    """无参数。复用已核验销量/单条单份金额证据，再按标准组合和阶段汇总。
    输出学习报告，不改变价格、优惠、原始数据或历史账单。
    """
    signature = calculation_signature()
    sales, _, evidence = read_choices()
    evidence = evidence.loc[evidence['商品组'].isin(TARGET)].copy()
    # 金额证据已排除混单；销量继续从全部已完成真实订单条目读取。
    from shop_analytics.meituan_exclusions import exclusion_reasons
    from check_meituan_order_costs import assign_business_dates
    items, raw = read_items(False)
    dates = assign_business_dates(raw[['门店id','订单编号','日期','订单状态','是否预订单','完成时间']])
    real = dates.loc[dates['订单状态'].eq('已完成') & exclusion_reasons(dates).eq('') & dates['经营归属日期'].between('2026-09-01','2026-09-30')]
    items = items.loc[items['订单编号'].isin(real['订单编号'])].merge(real[['订单编号','经营归属日期']], on='订单编号', validate='many_to_one')
    items['商品组'] = items.apply(lambda r:product_group(r['商品名称'],r['候选标准商品']),axis=1)
    items = items.loc[items['商品组'].isin(TARGET)]
    summary, specific = [], []
    for label, start, end, days in PERIODS:
        selection = items.loc[items['经营归属日期'].between(start,end)]
        money = evidence.loc[evidence['经营归属日期'].between(start,end)]
        for group in TARGET:
            units = selection.loc[selection['商品组'].eq(group)]
            sample = money.loc[money['商品组'].eq(group)]
            summary.append({'阶段':label,'商品组':group,'营业天数':days,'销量':int(units['数量'].sum()),
                '日均份数':float(units['数量'].sum())/days,'涉及订单':units['订单编号'].nunique(),**money_summary(sample)})
        for (group,standard), units in selection.groupby(['商品组','候选标准商品']):
            sample = money.loc[money['商品组'].eq(group)&money['实际组合'].eq(standard)]
            specific.append({'阶段':label,'商品组':group,'标准组合':standard,'销量':int(units['数量'].sum()),
                '涉及订单':units['订单编号'].nunique(),**money_summary(sample)})
    summary, specific = pd.DataFrame(summary), pd.DataFrame(specific)
    lines = ['# 美团9月三类主食候选比较','',
        '销量包括加购和混合购物篮；金额样本只含单条单份主食订单。样本数少或为零不意味着该商品没有销量。',
        '贡献=已下载关联账单净应收-标准食材包装；未扣点金、代运营及共同费用，不是净利润。流量助手影响暂不另做归因，保留实际账单扣款。',
        '全月28个营业日，9月25至26日歇业；主比较分开退出前、退出后调价前与调价后完整日，11日和27日仅进入全月。', '',
        '## 类别比较',*markdown_table(summary),'',
        '## 具体标准组合',*markdown_table(specific),'',
        '## 单条单份逐单证据',*markdown_table(evidence),'',
        '## 使用边界',
        '- 不用3元当盈亏平衡线；它只是与前期保持一致的筛查阈值。',
        '- 全月均值混合不同阶段、优惠、配送距离和口味，不代表当前固定售价的保证收益。',
        '- 调价后只有3天，不据此认定长期稳定销量；缺少曝光无法评估重点展示后的增量效果。',
        '- 不将混单贡献分摊成单品利润，不把具体组合的少量高贡献样本推广到整个双拼类别。',
        '- 当前不降价、不重新报名神抢手；本报告用于确定继续核查的商品优先顺序，不自动变更平台设置。']
    if signature != calculation_signature():
        raise ValueError('计算期间输入变化')
    path = ROOT/'学习输出/美团9月三类主食候选比较.md'
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(summary.to_string(index=False))
    print(specific.loc[specific['阶段'].eq('退出后调价前')].to_string(index=False))
    print(path)
    return summary,specific


if __name__ == '__main__':
    main()
