"""三平台每单余额及同店保本情景；不改变现有成本计算与网页。"""

from decimal import Decimal, ROUND_CEILING

import pandas as pd

from check_same_store_balance import (
    read_taobao, calculate_meituan, calculate_jd, normalize_months,
    summarize_same_store, calculation_signature,
)
from check_same_store_expenses import normalize_expenses, deduct_recorded_expenses
from shop_analytics.config import PROJECT_DIR, SOURCE_DIR, SUPPLEMENT_FILE
from shop_analytics.store import load_store_daily
from shop_analytics.jd import decimal_amount
from inspect_jd_reports import table


def build_unit_metrics(months):
    """months：DataFrame，每平台每个完整月份一行，全部输入字段：
    平台、月份、有效订单、成本订单数、收入、推广费用、成本下限、成本上限。
    收入为未扣本次推广的商家收入，美团已加回主账户充值；成本含食材包装。
    调用方先校验完整月份与上游检查；金额必须非空，订单数必须为非负整数。

    返回保留全部输入字段，新增：每单收入、每单推广、每单成本下限/上限、
    扣推广前余额下限/上限、扣推广后余额下限/上限、
    每单扣推广前余额下限/上限、每单扣推广后余额下限/上限。
    金额Decimal；有效订单为零时每单指标为None，不填零、不取区间中点。
    """
    if months.empty or months[["平台", "月份"]].isna().any().any() or months.duplicated(["平台", "月份"]).any():
        raise ValueError("平台月表为空、键缺失或重复")
    rows = []
    for _, source in months.iterrows():
        row = source.to_dict()
        for key in ["有效订单", "成本订单数"]:
            value = decimal_amount(row[key])
            if value is None or value < 0 or value != int(value):
                raise ValueError("订单数须为非负整数")
            row[key] = int(value)
        if row["成本订单数"] > row["有效订单"]:
            raise ValueError("成本订单数超过有效订单数")
        for key in ["收入", "推广费用", "成本下限", "成本上限"]:
            row[key] = decimal_amount(row[key])
            if row[key] is None:
                raise ValueError("金额缺失或非有限值")
        if row["推广费用"] < 0 or not Decimal(0) <= row["成本下限"] <= row["成本上限"]:
            raise ValueError("推广或成本区间无效")
        n = row["有效订单"]
        for name, key in [("收入", "收入"), ("推广", "推广费用"), ("成本下限", "成本下限"), ("成本上限", "成本上限")]:
            row["每单" + name] = row[key] / n if n else None
        for bound, cost in [("下限", "成本上限"), ("上限", "成本下限")]:
            before = row["收入"] - row[cost]
            after = before - row["推广费用"]
            for label, value in [("扣推广前余额", before), ("扣推广后余额", after)]:
                row[label + bound] = value
                row["每单" + label + bound] = value / n if n else None
        rows.append(row)
    return pd.DataFrame(rows)


def build_breakeven(units, fees):
    """units：build_unit_metrics返回表，完整字段见该函数；每平台每月一行。
    使用平台、月份、有效订单、扣推广后余额下限/上限。
    fees：DataFrame，每月一行，全部字段为月份、已记录期间费用合计；金额非负。
    返回字段：月份、有效订单、期间费用、月度差额下限/上限、
    保本所需改善额下限/上限、现有订单每单需改善下限/上限、
    情景保本订单数下限/上限、情景新增订单数下限/上限、情景说明。
    情景保持平台结构、平均每单收入/成本/推广、期间费用不变，向上取整。
    每单余额非正时对应情景订单数为空；并非增加订单即可实现的预测。
    """
    if fees["月份"].isna().any() or fees["月份"].duplicated().any():
        raise ValueError("费用月份缺失或重复")
    if units.duplicated(["平台", "月份"]).any():
        raise ValueError("平台月份重复")
    rows = []
    for month, group in units.groupby("月份"):
        if set(group["平台"]) != {"淘宝闪购", "美团外卖", "京东外卖"}:
            raise ValueError("保本分析需要同月三个平台")
        selected = fees.loc[fees["月份"].eq(month), "已记录期间费用合计"]
        fixed = decimal_amount(selected.iloc[0]) if len(selected) == 1 else None
        if fixed is None or fixed < 0:
            raise ValueError("期间费用缺失或无效")
        n = int(group["有效订单"].sum())
        lo = sum(group["扣推广后余额下限"], Decimal(0))
        hi = sum(group["扣推广后余额上限"], Decimal(0))
        row = {"月份": month, "有效订单": n, "期间费用": fixed,
               "月度差额下限": lo - fixed, "月度差额上限": hi - fixed}
        for bound, total in [("下限", hi), ("上限", lo)]:
            gap = max(Decimal(0), fixed - total)
            target = int((fixed * n / total).to_integral_value(rounding=ROUND_CEILING)) if n and total > 0 else None
            row["保本所需改善额" + bound] = gap
            row["现有订单每单需改善" + bound] = gap / n if n else None
            row["情景保本订单数" + bound] = target
            row["情景新增订单数" + bound] = max(0, target - n) if target is not None else None
        row["情景说明"] = "静态情景，非销量预测；每单余额非正时不输出对应保本订单数"
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    """无参数；核验实时输入，生成6至8月Markdown报告，返回(每单指标表, 保本情景表)。"""
    signature = calculation_signature()
    tb = read_taobao()
    mt_daily, mt = calculate_meituan(write_report=False)
    _, jd_daily, jd = calculate_jd(write_report=False)
    platforms = normalize_months(tb, mt, jd)
    balances = summarize_same_store(platforms)
    expenses = normalize_expenses(pd.read_excel(SUPPLEMENT_FILE, sheet_name="期间费用", header=3, dtype={"门店编码": "string"}))
    totals = deduct_recorded_expenses(balances, expenses)
    tb_daily = load_store_daily(sorted(SOURCE_DIR.glob("2026-*/门店报表/*按天.xlsx")))
    if not tb_daily["门店编号"].astype(str).eq("1340420983").all():
        raise ValueError("淘宝门店不符")
    records = []
    for month in ["2026-06", "2026-07", "2026-08"]:
        valid = platforms.loc[platforms["月份"].eq(month)]
        if len(valid) != 3 or not valid["可汇总"].all():
            raise ValueError(f"{month}平台月份不完整")
        for platform, daily, monthly in [("淘宝闪购", tb_daily, tb), ("美团外卖", mt_daily, mt), ("京东外卖", jd_daily, jd)]:
            days = daily.loc[daily["日期"].dt.strftime("%Y-%m").eq(month)]
            row = monthly.loc[monthly["月份"].eq(month)].iloc[0]
            n = days["有效订单"].sum()
            if platform == "淘宝闪购":
                revenue = sum((Decimal(str(v)) for v in days["收入"]), Decimal(0))
                before = Decimal(str(row["月度扣食材包装后余额"]))
                after = Decimal(str(row["月度扣推广后余额"]))
                promo, lower, upper, count = before - after, revenue - before, revenue - before, n
            else:
                revenue = row["充值还原后收入" if platform == "美团外卖" else "收入"]
                promo = row["点金推广计入费用" if platform == "美团外卖" else "门店推广费用"]
                lower, upper, count = row["成本下限"], row["成本上限"], row["纳入成本订单数"]
            records.append(dict(zip(["平台", "月份", "有效订单", "成本订单数", "收入", "推广费用", "成本下限", "成本上限"],
                                    [platform, month, n, count, revenue, promo, lower, upper])))
    units = build_unit_metrics(pd.DataFrame(records))
    scenarios = build_breakeven(units, totals[["月份", "已记录期间费用合计"]])
    for _, row in scenarios.iterrows():
        original = totals.loc[totals["月份"].eq(row["月份"])].iloc[0]
        for bound in ["下限", "上限"]:
            if abs(row["月度差额" + bound] - original["扣已记录费用后余额" + bound]) > Decimal("0.0001"):
                raise ValueError("分析与既有同店余额未对平")
    if signature != calculation_signature():
        raise ValueError("计算期间输入变化，请重算")
    def display(frame):
        return frame.map(lambda value: f"{value:.2f}" if isinstance(value, Decimal) else value)
    columns = ["平台", "月份", "有效订单", "成本订单数", "每单收入", "每单推广", "每单成本下限", "每单成本上限", "每单扣推广前余额下限", "每单扣推广前余额上限", "每单扣推广后余额下限", "每单扣推广后余额上限"]
    lines = ["# 三平台每单余额与同店保本差距", "", "金额单位：元。仅分析完整的2026年6至8月；显示两位小数，计算不提前舍入。",
             "每单分母统一使用门店日报有效订单数。美团已确认未出餐退款订单不计成本，但保留日报订单数；因此这是含这些订单影响的平台整体平均，不是单笔商品利润。",
             "收入是平台扣款后的商家收入；美团已还原主账户推广充值。每单成本含食材包装，推广单独扣一次。区间不取中点。",
             "美团6月含20个营业日各30元推广估算，不能与实际消耗月份无条件比较。",
             "用户确认：只有三个平台收入；员工工资5000元不含本人；无燃气、社保、设备租赁费用。水电484元/月为平均分摊。",
             "期间费用7650.70元/月只扣一次，不强行分配到各平台。本报告未计老板劳动报酬，亦非实际现金流或审计净利润。", "",
             "## 平台每单对比", "", table(display(units[columns])), "", "## 同店保本差距", "", table(display(scenarios)), "",
             "改善额下限按当前余额上限计算，改善额上限按余额下限计算。每单需改善=改善额/现有有效订单。",
             "保本订单数=期间费用/当前加权每单扣推广后余额，向上取整。只有在平台占比、商品结构、每单收入成本推广、人员场地费用不变时才成立；扩单可能增加投放、人工和损耗，不构成销量或收益承诺。", "",
             "## 月度金额追溯", "", table(display(units[["平台", "月份", "收入", "推广费用", "成本下限", "成本上限", "扣推广后余额下限", "扣推广后余额上限"]]))]
    path = PROJECT_DIR / "学习输出/三平台每单余额与保本差距.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(table(display(units[columns])))
    print(table(display(scenarios)))
    print(path)
    return units, scenarios


if __name__ == "__main__":
    main()
