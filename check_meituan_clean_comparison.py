"""剔除三笔自刷后，正常经营与承担自刷费用的余额分开比较。"""

from decimal import Decimal as D
from pathlib import Path

import pandas as pd

from check_meituan_balance import main as load_balances, markdown_table
from check_meituan_promotion_change import PERIODS
from shop_analytics.jd import decimal_amount


FIELDS = ["日期", "有效订单", "真实有效订单", "纳入成本订单数", "自刷订单数",
          "经营调整后收入", "自刷直接费用", "点金推广计入费用", "成本下限", "成本上限",
          "余额下限", "余额上限", "核对状态"]


def summarize_clean_period(daily, start, end):
    """daily：美团修正日表，每日一行，全部所需字段如下，额外列忽略：
    日期(Timestamp)、有效订单(平台原值)、真实有效订单(仅扣三笔自刷)、
    纳入成本订单数(另排除未出餐退款)、自刷订单数，数量均非负整数；
    经营调整后收入、自刷直接费用、点金推广计入费用、成本下限、成本上限、
    余额下限、余额上限，金额均Decimal或可转数值；核对状态必须可计算。
    start/end为包含首尾的YYYY-MM-DD字符串。
    返回dict全部字段：起日、止日、天数、平台订单数、真实订单数、成本订单数、
    自刷订单数、日均真实订单、自刷直接费用、正常经营收入、点金费用、
    成本下限、成本上限；以及各下限/上限的实际余额、正常余额、正常日均余额、
    正常每单余额。真实订单0时每单余额None；日均除日历天数。
    正常余额=已调整实际余额+自刷直接费用；仅用于分析，不写回正式账本。
    """
    data = daily[FIELDS].copy()
    data["日期"] = pd.to_datetime(data["日期"], errors="raise")
    if data["日期"].isna().any() or data["日期"].duplicated().any():
        raise ValueError("日期缺失重复")
    if pd.Timestamp(start) > pd.Timestamp(end):
        raise ValueError("日期反向")
    group = data.loc[data["日期"].between(start, end)].sort_values("日期")
    dates = pd.date_range(start, end)
    if list(group["日期"]) != list(dates) or not group["核对状态"].eq("可计算").all():
        raise ValueError("日期不完整或待核验")
    for col in FIELDS[1:-1]:
        group[col] = group[col].map(decimal_amount)
        if group[col].isna().any():
            raise ValueError(f"{col}缺失或无效")
    for col in FIELDS[1:5]:
        if any(v < 0 or v != v.to_integral_value() for v in group[col]):
            raise ValueError("订单数量无效")
    for _, row in group.iterrows():
        if row["有效订单"]-row["自刷订单数"] != row["真实有效订单"] or row["纳入成本订单数"] > row["真实有效订单"]:
            raise ValueError("订单数未对平")
        if row["成本下限"] < 0 or row["成本上限"] < row["成本下限"] or row["自刷直接费用"] < 0:
            raise ValueError("成本或自刷费用异常")
        for bound, cost in [("下限", "上限"), ("上限", "下限")]:
            expected = row["经营调整后收入"]-row["点金推广计入费用"]-row["成本"+cost]
            if abs(expected-row["余额"+bound]) > D("0.000001"):
                raise ValueError("每日实际余额未对平")
    total = lambda col: sum(group[col], D(0))
    count, days, fee = total("真实有效订单"), D(len(dates)), total("自刷直接费用")
    result = {"起日": pd.Timestamp(start), "止日": pd.Timestamp(end), "天数": len(dates),
              "平台订单数": int(total("有效订单")), "真实订单数": int(count),
              "成本订单数": int(total("纳入成本订单数")), "自刷订单数": int(total("自刷订单数")),
              "日均真实订单": count/days, "自刷直接费用": fee,
              "正常经营收入": total("经营调整后收入")+fee, "点金费用": total("点金推广计入费用"),
              "成本下限": total("成本下限"), "成本上限": total("成本上限")}
    for bound in ["下限", "上限"]:
        actual = total("余额"+bound)
        result["实际余额"+bound] = actual
        result["正常余额"+bound] = actual+fee
        result["正常日均余额"+bound] = (actual+fee)/days
        result["正常每单余额"+bound] = (actual+fee)/count if count else None
    return result


def main():
    """无参数；写独立报告，返回期间汇总与变化区间，不覆盖正式余额。"""
    daily, _ = load_balances(False)
    summaries = pd.DataFrame([{"阶段": stage, **summarize_clean_period(daily, start, end)}
                              for stage, start, end in PERIODS])
    before, after = summaries.iloc[0], summaries.iloc[2]
    changes = pd.DataFrame([{"指标": metric,
        "变化下限": after[metric+"下限"]-before[metric+"上限"],
        "变化上限": after[metric+"上限"]-before[metric+"下限"]}
        for metric in ["正常余额", "正常日均余额", "正常每单余额", "实际余额"]])
    lines = ["# 美团剔除自刷后的推广前后复核", "",
        "当前口径替代含自刷大单的旧余额改善结论。前期8月14—20日，过渡期8月21—24日，后期8月25—31日。只比较美团33128323。", "",
        "## 期间结果", *markdown_table(summaries), "",
        "## 后期减前期", *markdown_table(changes), "",
        "## 如何理解",
        "- 正常余额排除自刷收入、食材包装及直接费用影响，保留点金、代运营及其他日级实际费用；它不是纯订单利润。",
        "- 实际余额仍承担自刷直接费用：正常余额减自刷直接费用。正式月表保留此实际余额，不把费用加回当收益。",
        "- 自刷费前期0元、过渡期13.32元、后期32.19元；三笔合计45.51元，不重复扣佣金保险。",
        "- 真实订单数仅从平台有效订单扣掉三笔自刷，成本订单数另排除确认未出餐退款；不能混用两个分母。",
        "- 每单为期间金额除真实订单数，不是把日级费用实际分摊给每笔订单。所有日均使用日历天数。",
        "- 套餐缺选菜仍保留成本区间，变化下限为后期下限减前期上限，上限反之，不取中点。",
        "- 同期神抢手补贴及售价变化、商品组合、代运营均可能影响结果；只观察同期变化，不能认定是关闭推广的因果效果。",
        "- 无法逐单识别刷单引起的代运营增量等间接费用，本次不反推或加回，继续保留实际扣费。",
        "- 未扣房租、人工、水电及店主劳动，不能据此称店铺已盈利。", "",
        "## 每日修正追溯", *markdown_table(daily.loc[daily["日期"].between("2026-08-14", "2026-08-31"), FIELDS])]
    path = Path(__file__).resolve().parent / "学习输出" / "美团剔除自刷后的推广前后复核.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(summaries.to_string(index=False))
    print(changes.to_string(index=False))
    print(path)
    return summaries, changes


if __name__ == "__main__":
    main()
