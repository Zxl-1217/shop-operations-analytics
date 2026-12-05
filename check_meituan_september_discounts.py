"""9月商家优惠与整单贡献核对，不推算取消优惠后的销量。"""
from decimal import Decimal as D
import re
import pandas as pd
from check_meituan_september_choices import ROOT, read_items, assign_business_dates, summarize_orders
from check_meituan_september_choices import normalize_transactions, markdown_table, calculation_signature, exclusion_reasons
from check_meituan_negative_orders import explain_order
from shop_analytics.jd import decimal_amount


def discount_parts(text):
    """text：订单报表的活动信息字符串。返回逐条字典列表，全部字段为：
    类别（配送优惠/红包/商品优惠/新客优惠/商家券/满减/其他）、原文、商家承担（Decimal或None）。
    未写承担额不填0；同类多条保留，不把优惠重复从收入扣除。
    """
    if not isinstance(text, str):
        return []
    result = []
    for part in text.split('/'):
        if not part.strip():
            continue
        category = ('配送优惠' if '配送费' in part else '红包' if '红包' in part else
                    '商品优惠' if '购买' in part else '新客优惠' if '新客' in part else
                    '商家券' if '商家代金券' in part else '满减' if part.startswith('满') else '其他')
        amounts = re.findall(r'商家承担[:：]\s*(\d+(?:\.\d+)?)元', part)
        result.append({'类别': category, '原文': part,
                       '商家承担': sum(map(D, amounts), D(0)) if amounts else None})
    return result


def contribution_band(lo, hi):
    """lo、hi：整单已知贡献下限、上限，Decimal元；3元仅为筛查线，不是盈亏平衡点。"""
    if lo > hi:
        raise ValueError('区间倒置')
    return ('明确负贡献' if hi < 0 else '跨零待定' if lo < 0 else
            '非负且至多3元' if hi <= 3 else '跨3元筛查线' if lo <= 3 else '超过3元')


def main():
    """无参数。只读9月真实完成订单、成本及账单，输出Markdown。
    返回逐单表：订单编号、日期、商品信息、商家活动支出、解析承担合计、解析差额、
    账单补贴支出、账单与订单优惠差额、主应收、附加净额、成本下限/上限、
    已知贡献下限/上限、筛查组、活动信息。金额元，混合购物篮不分摊到商品。
    """
    signature = calculation_signature()
    items, raw = read_items(False)
    dates = assign_business_dates(raw[['门店id', '订单编号', '日期', '订单状态', '是否预订单', '完成时间']])
    real = dates.loc[dates['订单状态'].eq('已完成') & exclusion_reasons(dates).eq('') & dates['经营归属日期'].between('2026-09-01', '2026-09-30')]
    raw = raw.loc[raw['订单编号'].isin(real['订单编号'])].copy()
    items = items.loc[items['订单编号'].isin(real['订单编号'])]
    if raw['订单编号'].duplicated().any() or set(items['订单编号']) != set(real['订单编号']):
        raise ValueError('订单覆盖或唯一性错误')
    costs = summarize_orders(items, raw[['订单编号', '日期', '订单状态', '是否部分退款', '是否全额退款']]).set_index('订单编号')
    if not costs['订单成本检查'].isin(['明细标准成本', '含缺选菜区间']).all():
        raise ValueError('成本未通过')
    frames = []
    for path in sorted((ROOT/'源数据报表/2026-09/门店订单明细').glob('*.xlsx')):
        if path.name.startswith('~$'):
            continue
        frame = pd.read_excel(path, sheet_name='订单明细', dtype=str)
        frame['来源文件'], frame['来源行'] = str(path), range(2, len(frame)+2)
        frames.append(frame)
    ledger = normalize_transactions(pd.concat(frames, ignore_index=True))
    primary = ledger.loc[ledger['交易类型'].eq('外卖订单')].set_index('订单编号')
    if primary.index.duplicated().any() or set(primary.index) != set(real['订单编号']):
        raise ValueError('主账单覆盖或重复')
    net = ledger.groupby('订单编号')['商家应收款'].sum()
    dates = real.set_index('订单编号')['经营归属日期']
    records, clauses = [], []
    for _, row in raw.iterrows():
        key = row['订单编号']
        parts = discount_parts(row['活动信息'])
        parsed = sum((p['商家承担'] for p in parts if p['商家承担'] is not None), D(0))
        stated = decimal_amount(row['商家活动支出'])
        bill = primary.loc[key]
        subsidy = decimal_amount(bill['商家对顾客的活动补贴'])
        if stated is None or subsidy is None:
            raise ValueError('优惠金额缺失')
        lo, hi = [decimal_amount(costs.loc[key, c]) for c in ['订单成本下限', '订单成本上限']]
        extra = net[key]-bill['商家应收款']
        explained = explain_order(bill['商家应收款'], bill['佣金(实付)'], bill['配送服务费(含补贴)'], extra, lo, hi)
        low, high = explained['已知贡献下限'], explained['已知贡献上限']
        records.append({'订单编号': key, '日期': dates[key], '商品信息': row['商品信息'],
                        '商家活动支出': stated, '解析承担合计': parsed, '解析差额': parsed-stated,
                        '账单补贴支出': -subsidy, '账单与订单优惠差额': -subsidy-stated,
                        '主应收': bill['商家应收款'], '附加净额': extra, '成本下限': lo, '成本上限': hi,
                        '已知贡献下限': low, '已知贡献上限': high, '筛查组': contribution_band(low, high),
                        '活动信息': row['活动信息']})
        clauses.extend({'订单编号': key, **p} for p in parts)
    result, detail = pd.DataFrame(records), pd.DataFrame(clauses)
    summary = result.groupby('筛查组', as_index=False).agg(订单数=('订单编号', 'size'),
        商家优惠合计=('商家活动支出', 'sum'), 贡献下限=('已知贡献下限', 'sum'), 贡献上限=('已知贡献上限', 'sum'))
    known = detail.loc[detail['商家承担'].notna()]
    categories = known.groupby('类别', as_index=False).agg(涉及订单=('订单编号', 'nunique'), 承担金额=('商家承担', 'sum'))
    mismatches = result.loc[result['解析差额'].abs().gt(D('.01')) | result['账单与订单优惠差额'].abs().gt(D('.01'))]
    thin = result.loc[result['已知贡献下限'].le(3)].sort_values('已知贡献下限')
    anomaly = result.loc[result['订单编号'].eq('ID:2002309340096380612')]
    lines = ['# 美团9月商家优惠与订单贡献核对', '',
        '范围：9月真实完成订单；贡献=关联账单净应收-食材包装标准成本。未扣点金、代运营和共同费用。',
        '3元仅为排查阈值，不是净利润或盈亏平衡线；缺选菜保留区间。优惠已计入主应收，不能重复扣减。', '',
        '## 贡献分布', *markdown_table(summary), '', '## 原文明确的商家优惠', *markdown_table(categories),
        '类别涉及订单可能重叠。未明示承担额的条款保留空值；优惠额不是取消活动后必然可增加的利润。',
        '分类金额为原文明示金额之和，不保证覆盖多份商品的整单优惠；以逐单商家活动支出和账单对账为准。', '',
        '## 优惠对账差异', *markdown_table(mismatches), '',
        '9月2日订单ID:3202283391112124285含3份双拼，14.1×3+3=45.3；9月6日订单ID:2102288910226125466含2份，14.1×2+3=31.2。活动文字均只列一次14.1，与解析差额对应。保留原文，不自动扩写其他订单。', '',
        '## 至少存在贡献不超过3元可能的订单', *markdown_table(thin), '',
        '## 9月20日价格疑点', *markdown_table(anomaly),
        '该条款记载现价32.21元，与用户确认的基础售价29.8元不同。仅凭活动文本无法解释差异；不擅自视为加价选项或改写售价。', '',
        '## 全部逐单证据', *markdown_table(result), '', '## 全部优惠条款', *markdown_table(detail), '',
        '账单截至9月30日，不含以后补记流水。相关性不是因果；不将整单亏损归因给其中某一个商品或优惠。']
    if signature != calculation_signature():
        raise ValueError('计算期间输入变化')
    path = ROOT/'学习输出/美团9月商家优惠与订单贡献核对.md'
    path.write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(summary.to_string(index=False))
    print(categories.to_string(index=False))
    print('订单数', len(result), '优惠对账差异', len(mismatches))
    print(thin[['订单编号', '已知贡献下限', '已知贡献上限', '筛查组']].to_string(index=False))
    print(path)
    return result


if __name__ == '__main__':
    main()
