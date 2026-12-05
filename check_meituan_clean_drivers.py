"""剔除刷单后的余额变化：单量、每单表现及点金代运营负担。"""

from decimal import Decimal as D
from itertools import product
from pathlib import Path

import pandas as pd

from check_meituan_balance import main as load_balances, markdown_table
from check_meituan_clean_comparison import summarize_clean_period
from check_meituan_promotion_change import PERIODS
from check_meituan_settlement import main as load_ledger
from shop_analytics.jd import decimal_amount


def volume_scenarios(before, after):
    """before/after：各一个期间汇总dict，全部必需键为真实订单数(正整数)、
    正常余额下限、正常余额上限(Decimal或数值)，可带额外字段。
    返回四行DataFrame，每行一种前后余额端点组合，全部字段：前期端点、
    后期端点、订单变化贡献、每单变化贡献、余额合计变化。
    以前期每单余额作基准：单量贡献=(后单数-前单数)*前每单；
    每单贡献=后单数*(后每单-前每单)。这是账面恒等式，不是因果或预测。
    同一行贡献可相加，不可把不同行的最小值拼起来当合计下限。
    """
    counts = []
    for summary in [before, after]:
        count = decimal_amount(summary["真实订单数"])
        lo, hi = [decimal_amount(summary["正常余额"+side]) for side in ["下限", "上限"]]
        if count is None or count <= 0 or count != count.to_integral_value():
            raise ValueError("需要正整数订单数")
        if lo is None or hi is None or lo > hi:
            raise ValueError("余额区间无效")
        counts.append(count)
    n0, n1 = counts
    rows = []
    for s0, s1 in product(["下限", "上限"], repeat=2):
        b0, b1 = decimal_amount(before["正常余额"+s0]), decimal_amount(after["正常余额"+s1])
        volume = (n1-n0)*(b0/n0)
        unit = n1*(b1/n1-b0/n0)
        if abs(volume+unit-(b1-b0)) > D("0.000001"):
            raise ValueError("变化贡献未对平")
        rows.append({"前期端点": s0, "后期端点": s1, "订单变化贡献": volume,
                     "每单变化贡献": unit, "余额合计变化": b1-b0})
    return pd.DataFrame(rows)


def main():
    """无参数，读取已核验日表和账单，返回(费用表,情景表)，只写独立报告。"""
    daily, _ = load_balances(False)
    ledger, _, _ = load_ledger(False)
    summaries, fee_rows, bridges = [], [], []
    for stage, start, end in [PERIODS[0], PERIODS[2]]:
        summary = summarize_clean_period(daily, start, end)
        summaries.append(summary)
        agency_rows = ledger.loc[ledger["账单日期"].between(start, end) & ledger["交易类型"].eq("代运营服务")]
        agency = -sum(agency_rows["商家应收款"], D(0))
        count = D(summary["真实订单数"])
        promo = summary["点金费用"]
        fee_rows.append({"阶段": stage, "真实订单数": int(count), "点金七天费用": promo,
                         "代运营七天费用": agency, "两项七天合计": promo+agency,
                         "点金每单负担": promo/count, "代运营每单负担": agency/count,
                         "两项每单负担": (promo+agency)/count})
        bridges.append({"阶段": stage,
                        "扣点金代运营前余额下限": summary["正常余额下限"]+promo+agency,
                        "扣点金代运营前余额上限": summary["正常余额上限"]+promo+agency,
                        "点金代运营费用": promo+agency,
                        "正常余额下限": summary["正常余额下限"], "正常余额上限": summary["正常余额上限"]})
    fees = pd.DataFrame(fee_rows)
    scenarios = volume_scenarios(*summaries)
    fee_saving = fees.iloc[0]["两项七天合计"]-fees.iloc[1]["两项七天合计"]
    lines = ["# 美团真实经营余额下降拆解", "",
        "前期8月14—20日150单，后期8月25—31日88单；均剔除自刷。过渡期单列在前一步报告。金额单位元。", "",
        "## 点金和代运营费用", *markdown_table(fees), "",
        "每单费用=期间费用/真实订单数，是统计比值，不是对真实订单逐笔分摊。代运营按实际扣款日核对，不把次日扣款挪回服务日，也不改用口述公式估算。", "",
        "## 费用前后核对", *markdown_table(pd.DataFrame(bridges)), "",
        f"两项总费用变化对七天余额的影响为+{fee_saving:.4f}元（前期费用减后期费用）。",
        "扣两项费用前的余额仍包括账单里的佣金、配送、保险、赏金联盟等，以及食材包装；不是毛收入或新增订单边际利润。加回仅作展示，正式余额没有改写。", "",
        "## 单量与每单变化情景", *markdown_table(scenarios), "",
        "选用前期每单正常余额为基准，将总变化分为订单变化贡献与每单变化贡献。此为恒等式，基准换成后期会改变两项分配，不改变总变化。",
        "因为前期余额端点同时进入两项贡献，两项区间存在关联；只允许同一行相加，不将各列最差情况独立拼接。", "",
        "## 经营解释边界",
        "- 正常余额排除三笔自刷及其45.51元直接费用，正式实际余额仍承担此项支出。未推算自刷引起的代运营间接费用。",
        "- 订单数下降会提高日级费用的每单比值，但两项总费用未必增加；必须区分总额与每单负担。",
        "- 套餐缺选菜保留区间，无中点假定；区间是数据不确定性，不是统计置信区间。",
        "- 不能据此证明关闭推广造成单量下降，也不能将前期平均余额作为买来一笔新增订单的可承受推广费。",
        "- 未扣房租、人工、水电和店主劳动成本；短期数据不能代表恢复推广后的收益。"]
    path = Path(__file__).resolve().parent / "学习输出" / "美团真实经营余额下降拆解.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(fees.to_string(index=False))
    print(pd.DataFrame(bridges).to_string(index=False))
    print(scenarios.to_string(index=False))
    print(path)
    return fees, scenarios


if __name__ == "__main__":
    main()
