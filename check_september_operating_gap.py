"""三平台9月经营缺口，静态算术情景不作为订单或利润预测。"""
from decimal import Decimal as D, ROUND_CEILING
import pandas as pd
from check_aug_sep_drivers import main as read_months, ROOT, normalize_expenses, markdown_table
from check_same_store_balance import calculation_signature


def static_orders(unit, burden, days):
    """unit为每单费用前贡献（Decimal元，正数），burden为月度待覆盖费用（元），
    days为营业天数（正整数）。返回向上取整月单量及营业日均单量。
    假定单均贡献与费用总额不变；不表示真实边际利润、获客能力或厨房产能。
    """
    if unit <= 0 or burden < 0 or days <= 0:
        raise ValueError('情景参数无效')
    orders = int((burden/unit).to_integral_value(rounding=ROUND_CEILING))
    return orders,D(orders)/D(days)


def main():
    """无参数。实时重算三平台月指标，读取已核验共同费用，输出独立经营缺口报告。
    9月营业天数28来自用户确认25、26日全店歇业，不根据零订单推断停业。
    费用前贡献仅加回补充资料推广、代运营及自刷直接费用，其他实际扣款不再扣。
    """
    signature = calculation_signature()
    months,_ = read_months()
    sep = months.loc[months['月份'].eq('2026-09')].copy()
    if len(sep) != 3 or sep['平台'].duplicated().any():
        raise ValueError('平台覆盖不完整')
    expenses = normalize_expenses(pd.read_excel(ROOT/'补充资料.xlsx',sheet_name='期间费用',header=3,dtype={'门店编码':'string'}))
    costs = expenses.loc[expenses['月份'].eq('2026-09')]
    if set(costs['费用项目']) != {'店面租金','员工工资','水电费'} or not costs['费用记录检查'].eq('通过').all():
        raise ValueError('共同费用未通过')
    fixed = sum(costs['计入金额'],D(0))
    days,n = 28,int(sep['订单数'].sum())
    promo,agency,self_fee = [sum(sep[c],D(0)) for c in ['推广费','代运营费','自刷直接费用']]
    core_lo,core_hi = [sum(sep['费用前贡献'+s],D(0)) for s in ['下限','上限']]
    lo,hi = [sum(sep['余额'+s],D(0)) for s in ['下限','上限']]
    if abs(core_lo-promo-agency-self_fee-lo)>D('.00001') or abs(core_hi-promo-agency-self_fee-hi)>D('.00001'):
        raise ValueError('贡献与余额未对平')
    rows = []
    for _,r in sep.iterrows():
        count = D(int(r['订单数']))
        rows.append({'平台':r['平台'],'订单数':int(count),'营业日均订单':count/D(days),
            '每单费用前贡献下限':r['费用前每单下限'],'每单费用前贡献上限':r['费用前每单上限'],
            '补充推广费':r['推广费'],'每单分摊补充推广费':r['推广费']/count,
            '扣推广等后单均余额下限':r['余额下限']/count,'扣推广等后单均余额上限':r['余额上限']/count,
            '月度余额下限':r['余额下限'],'月度余额上限':r['余额上限']})
    platform = pd.DataFrame(rows)
    bridge = pd.DataFrame([
        {'项目':'费用前贡献','下限':core_lo,'上限':core_hi},
        {'项目':'扣补充资料推广费','下限':-promo,'上限':-promo},
        {'项目':'扣代运营','下限':-agency,'上限':-agency},
        {'项目':'扣自刷直接费用','下限':-self_fee,'上限':-self_fee},
        {'项目':'三平台余额','下限':lo,'上限':hi},
        {'项目':'扣共同费用','下限':-fixed,'上限':-fixed},
        {'项目':'最终余额','下限':lo-fixed,'上限':hi-fixed}])
    scenarios = []
    for label,burden in [('保留9月全部上述费用',fixed+promo+agency+self_fee),
                         ('仅移除已结束代运营的静态情景',fixed+promo+self_fee)]:
        for endpoint,core in [('成本较低端',core_hi),('成本较高端',core_lo)]:
            required, daily = static_orders(core/D(n),burden,days)
            scenarios.append({'情景':label,'成本端点':endpoint,'假定费用前每单贡献':core/D(n),
                '月费用负担':burden,'静态月单量':required,'静态营业日均订单':daily,
                '比9月增加订单':required-n,'单量不变所需每单贡献':burden/D(n)})
    scenario = pd.DataFrame(scenarios)
    lines = ['# 9月三平台经营缺口与优先事项','',
        f'9月真实成本订单合计{n}笔；用户确认营业28天，营业日均{D(n)/D(days):.2f}笔。三平台订单相加，不是去重顾客数。', '',
        '## 平台经营结果',*markdown_table(platform),'',
        '费用前贡献已扣标准食材包装和平台内其他收支，仅加回补充资料推广、代运营、自刷直接费用。按月分摊不是每笔订单的边际贡献；推广每单费用不是获客成本或ROI。', '',
        '## 全店收支',*markdown_table(bridge),'',
        f'三平台余额仅覆盖共同费用约{lo/fixed:.2%}至{hi/fixed:.2%}。共同费用{fixed:.2f}元只扣一次；不含店主劳动成本。',
        f'即使只在算术上移除全部补充推广及代运营支出、仍保留同样销量与费用前贡献，缺口仍为{fixed-core_hi:.2f}至{fixed-core_lo:.2f}元。这不是停广告后的预测；停止推广可能减少订单。', '',
        '## 静态覆盖费用情景',*markdown_table(scenario),'',
        '静态月单量=月费用负担/9月费用前单均贡献，向上取整。假定平台和商品结构、单均贡献、固定推广预算及营业28天不变，不承诺订单可获得。扩单可能增加推广、人工、损耗；当月平均贡献含月内其他收支，不是已验证的边际利润。',
        '若保持630单，用所需每单贡献减去当前费用前单均贡献即可看出差距，不能将此差距直接变成建议涨价幅度。代运营移除情景不是10月预测。', '',
        '## 工作优先级',
        '- 美团：结合8至9月分解，单量下降明显、费用前单均贡献并未同步下降；先看经营日真实订单和当前商品承接情况，不再追究具体神券或流量助手因果。',
        '- 淘宝：先检查订单量与推广效率，保持现有贡献口径；不能从推广费/全店订单推断广告转化。',
        '- 京东：订单增加不代表余额同比例增加，优先核对每单贡献偏低的商品与费用结构，暂不只追求扩量。',
        '- 三平台月余额均为正，不据此关闭任一平台；也不能将正余额叫作覆盖全部固定费用后的盈利。',
        '- 下一阶段优先按营业日跟踪订单、费用前贡献和实际推广，不同时大幅更改价格、活动及预算，以免无法判断结果。', '',
        '套餐未知选择保留成本区间，不取中点；不分析神券或流量助手对订单的影响，但保留真实资金收支。']
    if signature != calculation_signature():
        raise ValueError('计算期间输入变化')
    path=ROOT/'学习输出/9月三平台经营缺口与优先事项.md'
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(platform.to_string(index=False))
    print(bridge.to_string(index=False))
    print(scenario.to_string(index=False))
    print(path)
    return platform,bridge,scenario


if __name__ == '__main__':
    main()
