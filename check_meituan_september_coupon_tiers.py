"""按已确认神券规则核对9月订单，不以规则金额替代实际账单。"""
from decimal import Decimal as D
import re
import pandas as pd
from check_meituan_september_discounts import main as read_contributions
from check_meituan_september_choices import ROOT, markdown_table, calculation_signature

LIMITS = [(20, 5), (28, 6), (38, 9), (48, 11), (58, 12), (68, 14), (88, 15), (128, 18)]


def base_cap(amount):
    """amount：不含配送费、已扣其他优惠的整单神券前金额，Decimal元。
    返回商家基础补贴上限Decimal元；不含2元追补，不是应扣金额。
    """
    if amount < 0:
        raise ValueError('券前金额为负')
    return D(next((cap for boundary, cap in LIMITS if amount < boundary), 22))


def reconstruct(row):
    """row：订单报表单行字典/Series，所需全部字段：神券订单、商品信息、
    活动信息、包装费、配送费、订单实付。后三项为元，可转Decimal。
    返回字典：核对状态；成功时另有商品现价合计、其他优惠、券前价、红包金额、
    商家神券承担、平台神券承担、基础上限、含追补上限、平台上限、实付校验差额。
    商品信息逐项读取单价*数量；普通购买折扣已体现在单价，不再扣。
    商品折扣券、特殊减配追补或无法识别条款保留待核验，不推算。
    """
    if row['神券订单'] != '是':
        return {'核对状态': '非神券订单'}
    text = row['活动信息']
    if not isinstance(text, str):
        return {'核对状态': '待核验：活动信息缺失'}
    if '商品折扣券' in text or '减配追补' in text:
        return {'核对状态': '待核验：折扣券或减配追补'}
    prices = []
    for item in row['商品信息'].split('/'):
        match = re.search(r'单价(\d+(?:\.\d+)?)\*数量(\d+(?:\.\d+)?)$', item.strip())
        if not match:
            return {'核对状态': '待核验：商品金额格式'}
        prices.append(D(match[1])*D(match[2]))
    other, delivery_discount = D(0), D(0)
    coupons = []
    for part in text.split('/'):
        if part.startswith('购买'):
            continue
        if part.startswith('用户使用了支付红包减'):
            total = re.search(r'支付红包减(\d+(?:\.\d+)?)元', part)
            merchant = re.search(r'商家承担:(\d+(?:\.\d+)?)元', part)
            platform = re.search(r'美团承担:(\d+(?:\.\d+)?)元', part)
            if not all([total, merchant, platform]):
                return {'核对状态': '待核验：红包承担不完整'}
            coupons.append(tuple(D(m[1]) for m in [total, merchant, platform]))
            continue
        if part.startswith('减配送费'):
            # 顾客配送优惠以标示额封顶实际配送费，不减入商品券前价。
            match = re.match(r'减配送费(\d+(?:\.\d+)?)元', part)
            if not match:
                return {'核对状态': '待核验：配送优惠格式'}
            delivery_discount += D(match[1])
            continue
        match = re.match(r'(?:门店新客立减|满\d+(?:\.\d+)?元减|用户使用了商家代金券减|用户使用了美团红包减|用户使用津贴减)(\d+(?:\.\d+)?)元', part)
        if not match:
            return {'核对状态': '待核验：未知优惠条款'}
        other += D(match[1])
    if len(coupons) != 1:
        return {'核对状态': '待核验：神券红包数量不为1'}
    total, merchant, platform = coupons[0]
    if total != merchant+platform:
        return {'核对状态': '待核验：红包承担不平'}
    before = sum(prices, D(0))+D(str(row['包装费']))-other
    if before < 0:
        return {'核对状态': '待核验：券前价为负'}
    delivery = max(D(0), D(str(row['配送费']))-delivery_discount)
    difference = before-total+delivery-D(str(row['订单实付']))
    cap = base_cap(before)
    platform_cap = max([D(0)]+[D(n) for n in [5,6,9,11,12,14,15,18,22] if merchant >= n])
    status = ('待核验：实付不平' if abs(difference) > D('.01') else
              '待核验：商家承担高于规则上限' if merchant > cap+2 else
              '待核验：平台承担高于规则上限' if platform > platform_cap else '金额对平且未超上限')
    return {'核对状态': status, '商品现价合计': sum(prices,D(0)), '其他优惠': other,
            '券前价': before, '红包金额': total, '商家神券承担': merchant, '平台神券承担': platform,
            '基础上限': cap, '含追补上限': cap+2, '平台上限': platform_cap, '实付校验差额': difference}


def main():
    """无参数。读取9月订单，复用账单贡献表，输出逐单档位及低贡献神券清单。
    输出为独立Markdown，不更新原始Excel，不重算历史余额。
    """
    signature = calculation_signature()
    contributions = read_contributions()
    frames = [pd.read_csv(p, encoding='gb18030', dtype=str) for p in
              (ROOT/'源数据报表/2026-09/订单报表/美团外卖').glob('*.csv')]
    raw = pd.concat(frames, ignore_index=True)
    raw = raw.loc[raw['订单编号'].isin(contributions['订单编号'])]
    if raw['订单编号'].duplicated().any() or set(raw['订单编号']) != set(contributions['订单编号']):
        raise ValueError('订单覆盖不一致')
    audit = pd.DataFrame([{'订单编号': r['订单编号'], **reconstruct(r)} for _, r in raw.iterrows()])
    audit = audit.merge(contributions[['订单编号','日期','已知贡献下限','已知贡献上限','筛查组','活动信息','商品信息']], on='订单编号', validate='one_to_one')
    summary = audit.groupby('核对状态', as_index=False).agg(订单数=('订单编号','size'))
    thin = audit.loc[audit['已知贡献下限'].le(3) & audit['核对状态'].ne('非神券订单')]
    groups = thin.groupby(['筛查组','核对状态'], as_index=False).agg(订单数=('订单编号','size'))
    lines = ['# 美团9月神券档位与低贡献核对', '',
        '规则自2026-06-24生效，9月未调整。券前价不含配送费；商品现价已含普通商品折扣，不重复扣。',
        '2元追补包含在商家神券承担内，并参与平台补贴档位。上限不是应扣数，也不是保证平台出资数。',
        '本次采用商品明细现价，不以口述菜单标价覆盖订单实际记录。实付对平是金额一致性检查，不证明后台券档位选择过程。', '',
        '2026-10-04补证：另有运营报名的旧神券活动，9月13日撤销，已领券后续核销规则尚未确认。未超新阶梯上限仅表示相容，不能证明订单核销的是新阶梯神券；不按承担金额强行归属活动。', '',
        '## 核对覆盖', *markdown_table(summary), '', '## 低贡献神券订单分布', *markdown_table(groups), '',
        '贡献未扣点金、代运营及共同费用；3元仅为筛查阈值，成本区间跨零不能认定实际亏损。', '',
        '## 低贡献逐单证据', *markdown_table(thin), '', '## 全部逐单证据', *markdown_table(audit), '',
        '特殊商品券/减配追补保留待核验。实付不平或超上限只表示现有明细与规则不能完整解释，不认定平台错误收费。',
        '不使用191笔红包乘2元估算可实现利润；取消追补可能改变平台出资、顾客优惠与销量。历史贡献仍采用实际账单。']
    if signature != calculation_signature():
        raise ValueError('输入在计算期间变化')
    path = ROOT/'学习输出/美团9月神券档位与低贡献核对.md'
    path.write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(summary.to_string(index=False))
    print(groups.to_string(index=False))
    print(audit.loc[audit['核对状态'].str.contains('实付不平|高于规则'), ['订单编号','券前价','商家神券承担','基础上限','实付校验差额','核对状态']].to_string(index=False))
    print(path)
    return audit


if __name__ == '__main__':
    main()
