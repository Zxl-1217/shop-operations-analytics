"""关闭限时爆单推广前后观察，不更新网页或修改原始数据。"""

from decimal import Decimal
from pathlib import Path

import pandas as pd

from check_meituan_balance import main as load_balances, money, markdown_table


FIELDS = ["日期", "有效订单", "纳入成本订单数", "缺选菜套餐条目数",
          "充值还原后收入", "点金推广计入费用", "成本下限", "成本上限",
          "余额下限", "余额上限", "是否推广估算", "核对状态"]
PERIODS = [("关闭前", "2026-08-14", "2026-08-20"),
           ("过渡期", "2026-08-21", "2026-08-24"),
           ("关闭后", "2026-08-25", "2026-08-31")]


def summarize_period(daily, start, end):
    """汇总美团门店33128323一个闭区间，缺日期或待核验时拒绝计算。

    daily: DataFrame，每日一行，必须且仅需以下12字段（允许额外列）：
      日期(Timestamp)、有效订单(日报订单数)、纳入成本订单数、缺选菜套餐条目数
      (以上数量为非负整数)、充值还原后收入、点金推广计入费用、成本下限、
      成本上限、余额下限、余额上限(以上金额为Decimal或可转换数值)、
      是否推广估算(bool)、核对状态(str，必须为可计算)。
    start/end: YYYY-MM-DD字符串或Timestamp，包含首尾日期。
    返回dict全部字段：起日、止日、天数、有效订单、纳入成本订单数、
      缺选菜套餐条目数、推广估算天数、充值还原后收入、点金推广计入费用、
      成本下限、成本上限、余额下限、余额上限、日均订单、日均余额下限、
      日均余额上限、每单余额下限、每单余额上限。
    日均除以日历天数；每单除以日报有效订单数，零订单返回None。
    """
    data = daily[FIELDS].copy()
    data["日期"] = pd.to_datetime(data["日期"], errors="raise")
    if data["日期"].isna().any() or data["日期"].duplicated().any():
        raise ValueError("日期缺失或重复")
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if end < start:
        raise ValueError("结束日期早于开始日期")
    span = pd.date_range(start, end)
    group = data.loc[data["日期"].between(start, end)].sort_values("日期")
    if list(group["日期"]) != list(span) or not group["核对状态"].eq("可计算").all():
        raise ValueError("期间缺日或有待核验记录")
    result = {"起日": start, "止日": end, "天数": len(span)}
    for col in ["有效订单", "纳入成本订单数", "缺选菜套餐条目数"]:
        values = [money(v) for v in group[col]]
        if any(v is None or v < 0 or v != v.to_integral_value() for v in values):
            raise ValueError(f"{col}必须为非负整数")
        result[col] = int(sum(values))
    if group["是否推广估算"].isna().any() or not group["是否推广估算"].isin([True, False]).all():
        raise ValueError("推广估算标记缺失或无效")
    result["推广估算天数"] = int(group["是否推广估算"].sum())
    for col in FIELDS[4:10]:
        values = [money(v) for v in group[col]]
        if any(v is None for v in values):
            raise ValueError(f"{col}缺失")
        result[col] = sum(values, Decimal(0))
    for _, row in group.iterrows():
        lo, hi = money(row["成本下限"]), money(row["成本上限"])
        net = money(row["充值还原后收入"]) - money(row["点金推广计入费用"])
        if lo < 0 or hi < lo or money(row["余额下限"]) != net-hi or money(row["余额上限"]) != net-lo:
            raise ValueError("成本区间或余额恒等式错误")
    days, orders = Decimal(len(span)), Decimal(result["有效订单"])
    result["日均订单"] = orders / days
    for bound in ["下限", "上限"]:
        result[f"日均余额{bound}"] = result[f"余额{bound}"] / days
        result[f"每单余额{bound}"] = result[f"余额{bound}"] / orders if orders else None
    return result


def main():
    """无参数。读取已核验日表，输出对照Markdown；返回(期间汇总,变化区间)。"""
    daily, _ = load_balances(False)
    summary = pd.DataFrame([{"阶段": label, **summarize_period(daily, start, end)}
                            for label, start, end in PERIODS])
    before, after = summary.iloc[0], summary.iloc[2]
    changes = []
    for metric in ["余额", "日均余额", "每单余额"]:
        changes.append({"指标": metric, "变化下限": after[metric+"下限"]-before[metric+"上限"],
                        "变化上限": after[metric+"上限"]-before[metric+"下限"]})
    change = pd.DataFrame(changes)
    lines = ["# 美团关闭限时爆单推广前后观察", "",
             "仅美团门店33128323；单位元。余额已扣食材、包装及点金推广，未扣共同期间费用和店主劳动成本，不是净利润。",
             "前后各取完整七天，均覆盖每个星期几一次；8月21日至24日单列过渡期。关闭发生于8月22日，具体时刻未知。",
             "8月21日鳗鱼套餐、22日猪排套餐、24日双拼饭同时存在补贴退出和售价调整；代运营仍在进行。此表是同期变化，不是关闭推广的因果效果。", "",
             "## 期间汇总", *markdown_table(summary), "", "## 关闭后减关闭前",
             *markdown_table(change), "",
             f"日均订单变化：{after['日均订单']-before['日均订单']:.4f}单。",
             "变化区间使用后期下限减前期上限、后期上限减前期下限，不取成本中点。每单分母是日报有效订单，成本纳入订单另列。", "",
             "## 每日明细", *markdown_table(daily.loc[daily["日期"].between("2026-08-14", "2026-08-31"), FIELDS]), "",
             "## 口径与限制",
             "- 充值还原后收入仅加回主账户推广充值。赏金联盟、代运营及其他已在日报扣除的费用不再重复扣除。",
             "- 账单扣款与服务发生日期可能不同，本表沿用已核验日报口径，不把次日扣费自动挪回前一天。",
             "- 套餐缺选菜保留成本上下限；推广估算天数单列。七天样本较短，不能推断长期增量获客或复购效果。",
             "- 常规6%推广仍开启，此比较不是有推广与无推广的对照。"]
    path = Path(__file__).resolve().parent / "学习输出" / "美团关闭限时爆单推广前后观察.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(summary.to_string(index=False))
    print(change.to_string(index=False))
    print(path)
    return summary, change


if __name__ == "__main__":
    main()
