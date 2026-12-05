"""美团月度每单余额变化分解，保留成本区间与推广估算限制。"""

from decimal import Decimal

import pandas as pd

from check_meituan_balance import main as calculate_meituan
from check_same_store_balance import calculation_signature
from check_unit_balances import build_unit_metrics
from shop_analytics.config import PROJECT_DIR
from inspect_jd_reports import table


def decompose_changes(months, base_month, target_month):
    """months为DataFrame，每平台每月一行，要求仅有美团外卖。
    全部输入字段：平台、月份、有效订单、成本订单数、收入、推广费用、成本下限、成本上限。
    收入为主账户充值加回后的商家收入；成本含食材包装；金额可转Decimal。
    调用方须先确认完整自然月、数量对账及金额检查通过。
    base_month、target_month为YYYY-MM字符串，分别为基期和比较期，不能相同。

    返回(每单指标表, 变化分解表)。前表全部字段见build_unit_metrics说明。
    后表每因素一行，全部字段：因素、余额影响下限、余额影响上限。
    正数有利于余额，负数不利；单位元/单。收入和推广为单值影响，
    成本影响=[基期成本下限-比较期成本上限, 基期成本上限-比较期成本下限]。
    最后一行为总变化，不再作为因素相加；无中点、无因果或投放效果推断。
    零订单月份无法进行每单比较，直接报错。
    """
    if base_month == target_month or set(months["平台"]) != {"美团外卖"}:
        raise ValueError("须使用美团两个不同月份")
    units = build_unit_metrics(months)
    indexed = units.set_index("月份")
    if base_month not in indexed.index or target_month not in indexed.index:
        raise ValueError("比较月份缺失")
    a, b = indexed.loc[base_month], indexed.loc[target_month]
    if a["有效订单"] <= 0 or b["有效订单"] <= 0:
        raise ValueError("零订单月份不能计算每单变化")
    revenue = b["每单收入"] - a["每单收入"]
    promotion = a["每单推广"] - b["每单推广"]
    cost_lo = a["每单成本下限"] - b["每单成本上限"]
    cost_hi = a["每单成本上限"] - b["每单成本下限"]
    total_lo = b["每单扣推广后余额下限"] - a["每单扣推广后余额上限"]
    total_hi = b["每单扣推广后余额上限"] - a["每单扣推广后余额下限"]
    for total, cost in [(total_lo, cost_lo), (total_hi, cost_hi)]:
        if abs(total - revenue - promotion - cost) > Decimal("0.000000000001"):
            raise ValueError("变化因素未对平")
    result = pd.DataFrame([
        ["每单收入变化", revenue, revenue],
        ["每单食材包装成本变化", cost_lo, cost_hi],
        ["每单推广费用变化（含基期估算）", promotion, promotion],
        ["每单余额总变化", total_lo, total_hi],
    ], columns=["因素", "余额影响下限", "余额影响上限"])
    return units, result


def main():
    """无参数。实时计算美团6、7月，生成Markdown报告并返回每单指标与变化分解表。
    上游日表、月表完整字段见check_meituan_balance.build_daily_balances及
    summarize_balance_months；本方法明确裁剪成decompose_changes要求的8列。
    不改原始Excel，不改既有网页，不用商品标价反推收入。
    """
    before = calculation_signature()
    daily, monthly = calculate_meituan(write_report=False)
    records, context = [], []
    for month in ["2026-06", "2026-07"]:
        period = pd.Period(month, freq="M")
        selected = monthly.loc[monthly["月份"].eq(month)]
        days = daily.loc[daily["日期"].dt.strftime("%Y-%m").eq(month)]
        expected = pd.date_range(period.start_time, period.end_time.normalize())
        if len(selected) != 1 or not days["日期"].sort_values().reset_index(drop=True).equals(pd.Series(expected)):
            raise ValueError(f"{month}缺少完整自然月")
        row = selected.iloc[0]
        if row["月度状态"] != "完整月份" or not days["核对状态"].eq("可计算").all():
            raise ValueError(f"{month}未通过上游核对")
        n = days["有效订单"].sum()
        records.append({"平台": "美团外卖", "月份": month, "有效订单": n,
                        "成本订单数": row["纳入成本订单数"], "收入": row["充值还原后收入"],
                        "推广费用": row["点金推广计入费用"], "成本下限": row["成本下限"], "成本上限": row["成本上限"]})
        estimates = days.loc[days["是否推广估算"].eq(True), "点金推广计入费用"]
        context.append({"月份": month, "有效订单": n, "成本订单数": row["纳入成本订单数"],
                        "缺选菜套餐条目数": row["缺选菜套餐条目数"], "推广估算天数": row["推广估算天数"],
                        "推广估算金额": sum((Decimal(str(v)) for v in estimates), Decimal(0)),
                        "成本区间宽度": row["成本上限"] - row["成本下限"]})
    units, changes = decompose_changes(pd.DataFrame(records), "2026-06", "2026-07")
    if before != calculation_signature():
        raise ValueError("计算期间源数据或代码变化，请重新计算")
    def display(frame):
        return frame.map(lambda v: f"{v:.4f}" if isinstance(v, Decimal) else v)
    columns = ["月份", "有效订单", "每单收入", "每单成本下限", "每单成本上限", "每单推广",
               "每单扣推广前余额下限", "每单扣推广前余额上限", "每单扣推广后余额下限", "每单扣推广后余额上限"]
    lines = ["# 美团6月至7月每单余额变化分解", "", "范围：门店33128323，完整自然月；单位元。未扣共同期间费用或老板劳动报酬。",
             "每单=月度金额/日报有效订单数，不是每日均值的简单平均。成本排除订单另外列示，退款不再次从收入扣除。", "",
             "## 每单指标", "", table(display(units[columns])), "", "## 变化分解", "",
             "7月减6月；正影响增加余额、负影响减少余额。前三行合计等于总变化，最后一行不可重复相加。", "", table(display(changes)), "",
             "每单余额=每单收入-每单食材包装成本-每单推广。区间相减使用交叉端点，不拿同侧端点差当作变化范围。", "",
             "## 数据不确定性", "", table(display(pd.DataFrame(context))), "",
             "6月含20个营业日各30元推广估算，共600元。报告中的推广差额仅在该估算口径下成立，并不证明真实广告效率下降。",
             f"6月估算总金额每增加100元，6月每单余额下降100/{int(records[0]['有效订单'])}元，7月相对6月的降幅相应缩小；反之扩大。成本区间不包含推广估算误差。",
             "缺选菜套餐条目增加只说明不确定范围扩大，不等于真实成本一定上涨。成本变化还可能来自商品组合、每单件数等，不能解释成采购涨价。", "",
             "## 当前可确认与下一步", "",
             "1. 先看未扣推广的每单余额变化，避免把所有下降都归因于推广。",
             "2. 收入是主账户充值加回后的商家收入，不是顾客实付或商品标价；每单收入下降不能直接解释为售价下降。",
             "3. 下一步核对6、7月日报中营业额、商家活动、平台费用和其它收支的字段定义及金额对账，再拆每单收入。尚未核实前不推断促销或平台扣费是原因。",
             "4. 商品结构需要进一步按成本纳入订单及经营归属日期比较：每单商品份数、主食/套餐占比、缺选菜占比。缺少实际选择时仍保留区间，不伪造实际销量。",
             "5. 这里是账面金额变化分解，不是广告因果评估。暂不据此建议加投、停投或直接涨价。", "",
             "## 月度金额追溯", "", table(display(pd.DataFrame(records)))]
    path = PROJECT_DIR / "学习输出/美团6至7月每单余额变化分解.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(table(display(changes)))
    print(table(display(units[columns])))
    print(path)
    return units, changes


if __name__ == "__main__":
    main()
