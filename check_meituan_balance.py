"""美团每日/月度经营余额区间，独立核对版，不更新网页。"""

from decimal import Decimal
from pathlib import Path
import calendar
import pandas as pd

from check_meituan_item_rules import main as check_items
from check_meituan_order_costs import assign_business_dates, summarize_orders, reconcile_counts
from shop_analytics.meituan import build_meituan_daily_income
from shop_analytics.meituan_exclusions import exclusion_reasons

ROOT = Path(__file__).resolve().parent


def money(value):
    """转换可用金额为Decimal；缺失保留None，不自动变零。"""
    if pd.isna(value):
        return None
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("金额非有限值")
    return result


def build_daily_balances(income, orders, checks):
    """三参数均为已核验美团33128323的DataFrame。

    income：每日一行，从build_meituan_daily_income裁剪，全部输入字段：
      日期、报表原始收入、主账户充值加回金额、充值还原后收入、点金推广计入费用、
      是否推广估算、推广费用依据、收入检查、收入问题、收入处理依据。
    orders：成本纳入订单，每笔一行，已关联经营归属日期；全部输入字段：
      订单编号、经营归属日期、订单成本下限、订单成本上限、区间条目数、订单成本检查。
    checks：每日数量对账，每天一行，全部输入字段：
      日期、有效订单、已完成订单数、已完成但成本排除数、纳入成本订单数、数量检查。

    返回保留income、checks所有字段（日期不重复），新增：
      实际成本订单数、缺选菜套餐条目数、成本下限、成本上限、余额下限、余额上限、
      核对状态、核对问题。日期Timestamp；金额Decimal；余额不含房租等期间费用。
    缺数据或对账失败时不出余额；已对账且纳入订单为0的日期才允许零成本。
    """
    for frame, key in [(income, "日期"), (orders, "订单编号"), (checks, "日期")]:
        if frame[key].isna().any() or frame[key].duplicated().any():
            raise ValueError(f"{key}缺失或重复")
    if orders["经营归属日期"].isna().any():
        raise ValueError("成本订单缺少经营归属日期")
    data = income.merge(checks, on="日期", how="outer", validate="one_to_one")
    groups = {date: group for date, group in orders.groupby("经营归属日期")}
    dates = sorted(set(data["日期"]) | set(groups))
    data = data.set_index("日期").reindex(dates)
    rows = []
    for date, row in data.iterrows():
        group = groups.get(date, orders.iloc[:0])
        problems = []
        if row["数量检查"] not in ["通过", "零单一致"]:
            problems.append("每日订单数量未对平或缺日报")
        if pd.isna(row["纳入成本订单数"]) or row["纳入成本订单数"] != len(group):
            problems.append("成本订单数不完整")
        counts_valid = not problems
        if row["收入检查"] not in ["通过", "按估算计算"]:
            problems.append("收入或推广待核验")
        lower = upper = Decimal(0)
        cost_valid = True
        for _, order in group.iterrows():
            lo, hi = money(order["订单成本下限"]), money(order["订单成本上限"])
            if order["订单成本检查"] not in ["明细标准成本", "含缺选菜区间"] or lo is None or hi is None or lo < 0 or hi < lo:
                cost_valid = False
            else:
                lower += lo
                upper += hi
        if not cost_valid:
            problems.append("订单成本存在待核验项")
        # 汇总后保留成本表的四位小数，清除Excel浮点读取产生的尾差。
        lower = lower.quantize(Decimal("0.0001"))
        upper = upper.quantize(Decimal("0.0001"))
        restored, promo = money(row["充值还原后收入"]), money(row["点金推广计入费用"])
        if restored is None or promo is None:
            problems.append("计算金额缺失")
        valid = not problems
        rows.append({"日期":date, **row.to_dict(), "实际成本订单数":len(group),
                     "缺选菜套餐条目数":int(group["区间条目数"].sum()),
                     "成本下限":lower if cost_valid and counts_valid else None,
                     "成本上限":upper if cost_valid and counts_valid else None,
                     "余额下限":restored-promo-upper if valid else None,
                     "余额上限":restored-promo-lower if valid else None,
                     "核对状态":"可计算" if valid else "待核验", "核对问题":"；".join(problems)})
    return pd.DataFrame(rows)


def summarize_balance_months(daily):
    """daily为build_daily_balances返回日表，每天一行，字段见该函数说明。
    使用日期、核对状态、是否推广估算、纳入成本订单数、缺选菜套餐条目数及
    充值还原后收入、点金推广计入费用、成本上下限、余额上下限。
    输出每月一行：月份、统计起日、统计止日、数据天数、当月天数、可计算天数、
    推广估算天数、纳入成本订单数、缺选菜套餐条目数、充值还原后收入、
    点金推广计入费用、成本下限、成本上限、余额下限、余额上限、月度状态。
    当月有待核验日或期间缺日时整期金额不出；末月非完整月份标阶段汇总。
    """
    if daily["日期"].duplicated().any() or daily.empty:
        raise ValueError("日表为空或日期重复")
    data = daily.assign(月份=daily["日期"].dt.strftime("%Y-%m"))
    records = []
    for month, group in data.groupby("月份"):
        first, last = group["日期"].min(), group["日期"].max()
        days = calendar.monthrange(first.year, first.month)[1]
        valid_days = int(group["核对状态"].eq("可计算").sum())
        complete_span = len(group) == (last-first).days+1
        valid = valid_days == len(group) and complete_span
        full_month = first.day == 1 and last.day == days and len(group) == days
        record = {"月份":month, "统计起日":first, "统计止日":last, "数据天数":len(group),
                  "当月天数":days, "可计算天数":valid_days, "推广估算天数":int(group["是否推广估算"].fillna(False).sum()),
                  "纳入成本订单数":group["纳入成本订单数"].sum(min_count=1),
                  "缺选菜套餐条目数":group["缺选菜套餐条目数"].sum()}
        for column in ["充值还原后收入","点金推广计入费用","成本下限","成本上限","余额下限","余额上限"]:
            values = [money(v) for v in group[column]]
            record[column] = sum(values, Decimal(0)) if valid and all(v is not None for v in values) else None
        record["月度状态"] = ("完整月份" if full_month else "阶段汇总，非整月") if valid else "待核验，暂不出整期余额"
        records.append(record)
    return pd.DataFrame(records)


def markdown_table(frame):
    def fmt(value):
        if pd.isna(value): return "待核验"
        if isinstance(value, pd.Timestamp): return value.strftime("%Y-%m-%d")
        if isinstance(value, Decimal): return f"{value:.4f}"
        return str(value).replace("|", "\\|")
    return ["|"+"|".join(frame.columns)+"|", "|"+"|".join(["---"]*len(frame.columns))+"|"] + ["|"+"|".join(fmt(v) for v in row)+"|" for row in frame.itertuples(index=False,name=None)]


def main(write_report=True):
    """write_report为布尔值；False只返回每日和月度表，不写核对报告。
    日/月表额外返回自刷订单数、自刷本人实付、自刷订单应收、自刷关联净额、
    自刷直接费用、真实有效订单、经营调整后收入。前三笔未出餐成本排除；
    原账和平台有效订单保留，最终余额扣本人实付，实际扣费自然保留不再扣一次。
    """
    items, raw = check_items(write_report=False)
    orders = summarize_orders(items, raw[["订单编号","日期","订单状态","是否部分退款","是否全额退款"]])
    assigned = assign_business_dates(raw[["门店id","订单编号","日期","订单状态","是否预订单","完成时间"]])
    orders = orders.merge(assigned[["订单编号","经营归属日期"]],on="订单编号",validate="one_to_one")
    income = build_meituan_daily_income(sorted((ROOT/"源数据报表").glob("*/门店报表/美团外卖/*按天.csv")), ROOT/"补充资料.xlsx", ROOT/"美团外卖推广充值记录.xlsx")
    count_input = assigned[["经营归属日期","订单状态"]].rename(columns={"经营归属日期":"日期"})
    count_input["日期"] = count_input["日期"].dt.strftime("%Y%m%d")
    checks = reconcile_counts(income[["日期","有效订单","收入处理依据"]],count_input)
    excluded = assigned.loc[assigned["订单状态"].eq("已完成") & exclusion_reasons(assigned).ne("")].groupby("经营归属日期").size()
    checks["已完成但成本排除数"] = checks["日期"].map(excluded).fillna(0).astype(int)
    checks["纳入成本订单数"] = checks["已完成订单数"]-checks["已完成但成本排除数"]
    daily = build_daily_balances(
        income[["日期","报表原始收入","主账户充值加回金额","充值还原后收入","点金推广计入费用","是否推广估算","推广费用依据","收入检查","收入问题","收入处理依据"]],
        orders[["订单编号","经营归属日期","订单成本下限","订单成本上限","区间条目数","订单成本检查"]],
        checks[["日期","有效订单","已完成订单数","已完成但成本排除数","纳入成本订单数","数量检查"]])
    from check_meituan_settlement import normalize_transactions
    from shop_analytics.meituan_self_orders import reconcile_self_orders, apply_self_adjustments
    frames = []
    for path in sorted((ROOT/"源数据报表/2026-08/门店订单明细").glob("*.xlsx")):
        if path.name.startswith("~$"):
            continue
        frame = pd.read_excel(path, sheet_name="订单明细", dtype=str)
        frame["来源文件"] = str(path)
        frame["来源行"] = range(2, len(frame)+2)
        frames.append(frame)
    if not frames:
        raise ValueError("自刷调整需要8月账单")
    adjustments = reconcile_self_orders(normalize_transactions(pd.concat(frames, ignore_index=True)))
    daily = apply_self_adjustments(daily, adjustments)
    monthly = summarize_balance_months(daily)
    extra = daily.assign(月份=daily["日期"].dt.strftime("%Y-%m")).groupby("月份", as_index=False)[
        ["自刷订单数", "自刷本人实付", "自刷订单应收", "自刷关联净额", "自刷直接费用", "真实有效订单"]].sum()
    monthly = monthly.merge(extra, on="月份", validate="one_to_one")
    monthly["经营调整后收入"] = monthly["充值还原后收入"]-monthly["自刷本人实付"]
    if not write_report:
        return daily, monthly
    print("\n每日余额检查：\n"+daily["核对状态"].value_counts().to_string())
    print("\n月度/阶段余额：\n"+monthly.to_string(index=False))
    exceptions = daily.loc[daily["核对状态"].ne("可计算"),["日期","核对问题","收入问题"]]
    lines = ["# 美团每日与月度经营余额区间核对", "", "单位：元；仅美团门店33128323。未扣房租、水电、人工、税费等期间费用，不是净利润。",
             "经营调整后收入=充值还原后收入-自刷本人实付；余额下限=经营调整后收入-点金费用-成本上限，上限使用成本下限。没有取区间中点。",
             "三笔确认自刷均未出餐，食材包装成本为0。原账包含到账款和实际扣费，减本人付款后仅留下直接净费用45.51元，不重复扣佣金保险。平台有效订单原值保留，真实有效订单扣除三笔自刷。",
             "原门店收入已含其它支出，只加回主账户充值，再扣实际/获授权估算的点金消耗。退款不再次扣除；七笔确认未出餐及已取消订单不计成本。",
             "6月20日原有2.60元收入保留；6月21日按确认零收支计算。6月1至22日推广600元包含20天估算。",
             "四笔确认预订单使用经营归属日期汇总。成本源表本身为标准估算，套餐区间只反映缺选菜带来的变化，不是统计置信区间。",
             "商品描述金额与商品原价口径尚未全部核实；本版用门店报表收入，不以商品描述单价反推实收。仅供核对，未发布至网页。", "",
             "## 月度与阶段汇总", ""] + markdown_table(monthly)
    lines += ["", "## 待核验日期", ""] + (markdown_table(exceptions) if not exceptions.empty else ["无。"])
    lines += ["", "## 每日余额明细", ""] + markdown_table(daily[["日期","纳入成本订单数","缺选菜套餐条目数","充值还原后收入","点金推广计入费用","是否推广估算","成本下限","成本上限","余额下限","余额上限","核对状态"]])
    lines += ["", "## 每日原始收入与调整依据", ""] + markdown_table(daily[["日期","报表原始收入","主账户充值加回金额","充值还原后收入","有效订单","已完成但成本排除数","数量检查","推广费用依据","收入处理依据"]])
    path = ROOT/"学习输出/美团每日与月度经营余额区间核对.md"
    path.write_text("\n".join(lines),encoding="utf-8")
    print(path)
    return daily, monthly


if __name__ == "__main__":
    main()
