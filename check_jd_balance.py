"""京东订单、每日及月度余额区间核对；不更新正式网页。"""

from decimal import Decimal

import pandas as pd

from check_jd_costs import main as check_costs
from check_jd_package_rules import classify_orders
from inspect_jd_reports import ROOT, load_reports, parse_items, table
from shop_analytics.jd import decimal_amount


def summarize_order_costs(orders, items):
    """两个参数都是已核验京东门店的DataFrame。

    orders：每行一笔原始订单，全部输入字段：日期、订单编号、商品信息、订单核对状态。
      状态来自classify_orders，保留已确认取消订单供本函数排除，未知状态不能丢弃。
    items：每行一个非取消商品条目，全部输入字段：日期、订单编号、条目序号、
      数量、成本状态、条目成本下限、条目成本上限。来自build_item_costs裁剪。
      条目成本已经乘过数量，此处直接求和，不再次乘。

    返回每行一个非取消订单，全部字段：日期、订单编号、商品条目数、区间条目数、
      订单成本下限、订单成本上限、订单成本检查、订单成本问题。
    用原商品信息核对条目数、序号和数量。缺任一成本则整笔订单金额为空，不求部分和。
    """
    data = orders.copy()
    if data["订单编号"].isna().any() or data["订单编号"].duplicated().any():
        raise ValueError("订单编号缺失或重复")
    data["日期"] = pd.to_datetime(data["日期"], errors="raise").dt.normalize()
    detail = items.copy()
    detail["日期"] = pd.to_datetime(detail["日期"], errors="raise").dt.normalize()
    if data["日期"].isna().any() or detail[["日期", "订单编号", "条目序号"]].isna().any().any():
        raise ValueError("订单或条目关键字段为空")
    if detail.duplicated(["订单编号", "条目序号"]).any():
        raise ValueError("商品条目重复")
    data = data.loc[data["订单核对状态"].ne("已确认取消")]
    if not set(detail["订单编号"]).issubset(set(data["订单编号"])):
        raise ValueError("商品条目属于取消订单或未知订单")
    groups = dict(tuple(detail.groupby("订单编号")))
    rows = []
    for _, order in data.iterrows():
        group = groups.get(order["订单编号"], detail.iloc[:0]).sort_values("条目序号")
        expected = parse_items(order["商品信息"])
        problems = []
        if order["订单核对状态"] != "有完成时间":
            problems.append("订单状态待核验")
        if group["条目序号"].tolist() != list(range(1, len(expected) + 1)):
            problems.append("商品条目缺失或序号不完整")
        elif group["数量"].tolist() != [item["数量"] for item in expected]:
            problems.append("条目数量与原订单不一致")
        if not group["日期"].eq(order["日期"]).all():
            problems.append("条目日期与订单不一致")
        lower = upper = Decimal(0)
        for _, item in group.iterrows():
            lo, hi = decimal_amount(item["条目成本下限"]), decimal_amount(item["条目成本上限"])
            if item["成本状态"] not in ["标准商品成本", "已确认套餐区间"] or lo is None or hi is None or lo < 0 or hi < lo:
                problems.append("条目成本待核验")
            else:
                lower += lo
                upper += hi
        rows.append({"日期": order["日期"], "订单编号": order["订单编号"], "商品条目数": len(group),
                     "区间条目数": int(group["成本状态"].eq("已确认套餐区间").sum()),
                     "订单成本下限": lower if not problems else None,
                     "订单成本上限": upper if not problems else None,
                     "订单成本检查": "通过" if not problems else "待核验",
                     "订单成本问题": "；".join(dict.fromkeys(problems))})
    return pd.DataFrame(rows, columns=["日期", "订单编号", "商品条目数", "区间条目数", "订单成本下限", "订单成本上限", "订单成本检查", "订单成本问题"])


def build_daily_balances(income, orders):
    """按原报表日期关联，不借用美团跨日预订单规则。

    income：每日一行，build_jd_daily_income返回值裁剪，全部字段：日期、有效订单、
      收入、门店推广费用、扣推广后收入、收入检查、收入问题。
    orders：每行一个非取消订单，summarize_order_costs返回值，全部字段：日期、
      订单编号、商品条目数、区间条目数、订单成本下限、订单成本上限、
      订单成本检查、订单成本问题。

    返回保留income全部字段，新增：纳入成本订单数、区间条目数、成本下限、
      成本上限、余额下限、余额上限、每日检查、每日问题。
    日期取两表并集，避免订单有日期但日报缺失时被忽略。只有有效订单数为0，
    且确实没有非取消订单时可给零成本。任一成本、数量、收入异常均不出当天余额。
    """
    income, orders = income.copy(), orders.copy()
    for frame in [income, orders]:
        frame["日期"] = pd.to_datetime(frame["日期"], errors="raise").dt.normalize()
        if frame["日期"].isna().any():
            raise ValueError("汇总日期为空")
    if income["日期"].duplicated().any() or orders["订单编号"].duplicated().any() or orders["订单编号"].isna().any():
        raise ValueError("重复日报日期或订单编号异常")
    groups = dict(tuple(orders.groupby("日期")))
    dates = sorted(set(income["日期"]) | set(orders["日期"]))
    rows = []
    for date, row in income.set_index("日期").reindex(dates).iterrows():
        group = groups.get(date, orders.iloc[:0])
        problems = []
        count = decimal_amount(row["有效订单"])
        if count is None or count != len(group):
            problems.append("有效订单数不一致或缺日报")
        lower = upper = Decimal(0)
        for _, order in group.iterrows():
            lo, hi = decimal_amount(order["订单成本下限"]), decimal_amount(order["订单成本上限"])
            if order["订单成本检查"] != "通过" or lo is None or hi is None or lo < 0 or hi < lo:
                problems.append("订单成本待核验")
            else:
                lower += lo
                upper += hi
        cost_valid = not problems
        net = decimal_amount(row["扣推广后收入"])
        if row["收入检查"] != "通过" or net is None:
            problems.append("收入或推广待核验")
        rows.append({"日期": date, **row.to_dict(), "纳入成本订单数": len(group),
                     "区间条目数": int(group["区间条目数"].sum()),
                     "成本下限": lower if cost_valid else None, "成本上限": upper if cost_valid else None,
                     "余额下限": net - upper if not problems else None,
                     "余额上限": net - lower if not problems else None,
                     "每日检查": "通过" if not problems else "待核验", "每日问题": "；".join(dict.fromkeys(problems))})
    return pd.DataFrame(rows)


def summarize_monthly(daily):
    """daily为build_daily_balances输出的每日表（全部字段见该函数说明）。

    按月输出：月份、数据天数、应有天数、通过天数、纳入成本订单数、区间条目数、
      收入、门店推广费用、成本下限、成本上限、余额下限、余额上限、月度检查。
    当前仅支持已确认的6至8月完整自然月核对；缺日或待核验日期不输出整月金额。
    金额Decimal，日成本和月成本不提前四舍五入到两位。
    """
    if daily.empty or daily["日期"].isna().any() or daily["日期"].duplicated().any():
        raise ValueError("日表为空或日期异常")
    rows = []
    for month, group in daily.groupby(daily["日期"].dt.strftime("%Y-%m")):
        days = pd.Period(month).days_in_month
        valid_days = int(group["每日检查"].eq("通过").sum())
        valid = len(group) == days and valid_days == days
        row = {"月份": month, "数据天数": len(group), "应有天数": days, "通过天数": valid_days,
               "纳入成本订单数": int(group["纳入成本订单数"].sum()), "区间条目数": int(group["区间条目数"].sum())}
        amounts = {}
        for column in ["收入", "门店推广费用", "成本下限", "成本上限", "余额下限", "余额上限"]:
            values = [decimal_amount(value) for value in group[column]]
            if any(value is None for value in values):
                valid = False
                amounts[column] = None
            else:
                amounts[column] = sum(values, Decimal(0))
        row.update({column: value if valid else None for column, value in amounts.items()})
        row["月度检查"] = "通过" if valid else "待核验：缺日或日数据不完整"
        rows.append(row)
    return pd.DataFrame(rows)


def main(write_report=True):
    """write_report为布尔值；False只返回订单成本表、每日余额表、月度余额表。

    三张返回表完整字段见本文件三个汇总函数；网页调用False，不改写核对报告。
    """
    income, items = check_costs(write_report=write_report)
    raw = classify_orders(load_reports("订单报表"))
    orders = summarize_order_costs(raw[["日期", "订单编号", "商品信息", "订单核对状态"]], items[["日期", "订单编号", "条目序号", "数量", "成本状态", "条目成本下限", "条目成本上限"]])
    daily = build_daily_balances(income[["日期", "有效订单", "收入", "门店推广费用", "扣推广后收入", "收入检查", "收入问题"]], orders)
    monthly = summarize_monthly(daily)
    if not write_report:
        return orders, daily, monthly
    exceptions = daily.loc[daily["每日检查"].ne("通过")]
    lines = ["# 京东每日与月度经营余额区间核对", "", "门店23429767，2026年6至8月。未扣房租、水电、人工、税费等期间费用，不是净利润。", "",
             "余额下限=日报收入-门店推广消耗-食材包装成本上限；余额上限=日报收入-门店推广消耗-食材包装成本下限。",
             "日报收入不充值加回、不再扣日报支出；推广仅匹配23429767＋门店推广。零单日期仍保留日报收支和实际推广费用。",
             "已确认8笔取消订单不计成本；其余订单按源报表日期汇总。9个普通商品别名分量、配菜、包装已确认一致，适用于整个6至8月。",
             "13条套餐缺少实际选择，使用合法组合的标准成本范围，不取中点。成本为标准估算，区间不代表统计置信区间；商品单价不用于重算收入。",
             "本文件为核对结果，不更新网页或淘宝、美团快照。", "", "## 月度汇总", "", table(monthly), "",
             "## 待核验日期", "", table(exceptions) if not exceptions.empty else "无。", "",
             "## 每日明细", "", table(daily), "", "## 订单成本追溯", "", table(orders), "",
             "## 排除的取消订单", "", table(raw.loc[raw["订单核对状态"].eq("已确认取消"), ["日期", "订单编号", "订单核对状态"]])]
    path = ROOT / "学习输出/京东每日与月度经营余额区间核对.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print("ORDER CHECKS", orders["订单成本检查"].value_counts().to_dict())
    print("DAILY CHECKS", daily["每日检查"].value_counts().to_dict())
    print(monthly.to_string(index=False))
    print(path)
    return orders, daily, monthly


if __name__ == "__main__":
    main()
