"""京东收入、推广及商品成本核对，未确认名称不会填零或发布网页。"""

import re
from decimal import Decimal

import pandas as pd

from inspect_jd_reports import ROOT, load_reports, parse_items, table
from check_jd_package_rules import classify_orders, build_trial_options, MAINS
from shop_analytics.jd import build_jd_daily_income, decimal_amount

COST_FIELDS = ["商品或耗材名称", "成本计费单位", "食材单位成本", "包装耗材单位成本", "成本生效日期", "成本结束日期"]
PACKAGE_NAMES = {
    "单人餐超级自选双拼饭": ("单人自选双拼", "1人份"),
    "（单人餐）招牌鳗鱼饭+小串+小吃+饮料": ("鳗鱼单人套餐", "1人份"),
    "(单人餐)招牌猪排饭+小串+小吃+饮料": ("猪排单人套餐", "1人份"),
    "（单人餐）招牌猪排饭+小串+小吃+饮料": ("猪排单人套餐", "1人份"),
    "【超值自选】双人餐": ("超值双人餐", "2人份"),
}
# 用户确认2026年6至9月分量、配菜、包装一致；不外推到其他时期。
CONFIRMED_ALIASES = {
    "蒲烧鳗鱼&日式猪排双拼饭": "鳗鱼+猪排双拼饭",
    "照烧鸡肉&日式猪排双拼饭": "猪排+照烧鸡肉双拼饭",
    "日式烤肉&厚切猪排双拼饭": "猪排+烤肉双拼饭",
    "日式肥牛&厚切猪排双拼饭": "猪排+肥牛双拼饭",
    "番茄牛肉&日式猪排双拼饭": "猪排+番茄牛肉双拼饭",
    "蒲烧鳗鱼&香酥鳕鱼双拼饭": "鳗鱼+鳕鱼双拼饭",
    "日式肥牛&蒲烧鳗鱼双拼饭": "鳗鱼+肥牛双拼饭",
    "照烧鸡肉&蒲烧鳗鱼双拼饭": "鳗鱼+照烧鸡肉双拼饭",
    "软糯大福1颗(口味随机哦)": "软糯大福1颗",
    "香浓拉丝芝士1片": "香浓拉丝芝士",
}


def build_item_costs(orders, costs, options):
    """三个参数均为DataFrame，全部输入字段如下。

    orders：每行一笔京东订单，字段：日期、订单编号、商品信息、订单核对状态。
      状态由classify_orders生成；已确认取消不拆成本，其他状态原样留作检查。
    costs：每行一个标准商品，字段：商品或耗材名称、成本计费单位、食材单位成本、
      包装耗材单位成本、成本生效日期、成本结束日期。名称须唯一。
    options：build_trial_options返回的已确认套餐组合，每行一个合法组合，字段：
      套餐、可选组合、候选标准商品、食材成本、包装成本、试算合计。

    返回每行一个非取消订单商品条目，全部字段：日期、订单编号、条目序号、
      商品描述、单价、数量、商品名称、规格、标准商品或候选、成本状态、
      条目成本下限、条目成本上限、成本问题。
    原单价仅保留，不用于反推选菜或收入；上下限已乘购买份数，金额Decimal。
    只清洗末尾明确规格和括号形状，不自动丢掉口味、分量说明或猜测名称。
    """
    if orders["订单编号"].isna().any() or orders["订单编号"].duplicated().any():
        raise ValueError("订单编号缺失或重复")
    if costs["商品或耗材名称"].isna().any() or costs["商品或耗材名称"].duplicated().any():
        raise ValueError("成本名称缺失或重复")
    lookup = costs.set_index("商品或耗材名称")
    bounds = options.groupby("套餐")["试算合计"].agg(["min", "max"])
    rows = []
    for _, order in orders.iterrows():
        if order["订单核对状态"] == "已确认取消":
            continue
        date = pd.Timestamp(order["日期"]).normalize()
        for number, item in enumerate(parse_items(order["商品信息"]), 1):
            name, spec, standard, issue = "", "", "", ""
            lower = upper = None
            status = "待核验"
            match = re.fullmatch(r"(.+) ([12]人份|1罐|1瓶|1个|1块|1粒|1盒|1串)(?:（\2）)?", item["商品描述"])
            if not match:
                issue = "商品规格未识别"
            else:
                name, spec = match.groups()
                if order["订单核对状态"] != "有完成时间":
                    issue = "订单状态待核验"
                elif name in PACKAGE_NAMES:
                    standard, expected_spec = PACKAGE_NAMES[name]
                    if date < pd.Timestamp("2026-06-01") or date > pd.Timestamp("2026-09-30"):
                        issue = "日期超出京东套餐规则确认期间"
                    elif spec != expected_spec:
                        issue = "套餐规格与确认规则不一致"
                    else:
                        lower, upper = bounds.loc[standard, ["min", "max"]]
                        status = "已确认套餐区间"
                else:
                    normalized = name.replace("(", "（").replace(")", "）")
                    standard = CONFIRMED_ALIASES.get(name, MAINS.get(name, name if name in lookup.index else normalized))
                    if name in CONFIRMED_ALIASES and not pd.Timestamp("2026-06-01") <= date <= pd.Timestamp("2026-09-30"):
                        issue = "日期超出京东别名确认期间"
                    elif not spec.startswith("1"):
                        issue = "普通商品规格不是一个计费单位"
                    elif standard not in lookup.index:
                        issue = "没有标准商品对应关系"
                    else:
                        row = lookup.loc[standard]
                        begin, finish = pd.to_datetime(row["成本生效日期"]), pd.to_datetime(row["成本结束日期"])
                        food, pack = decimal_amount(row["食材单位成本"]), decimal_amount(row["包装耗材单位成本"])
                        if row["成本计费单位"] != "每份商品":
                            issue = "成本计费单位不是每份商品"
                        elif pd.isna(begin) or begin > date or (pd.notna(finish) and finish < date):
                            issue = "成本日期不适用"
                        elif food is None or pack is None or food < 0 or pack < 0:
                            issue = "单位成本缺失或无效"
                        else:
                            lower = upper = (food + pack).quantize(Decimal("0.0001"))
                            status = "标准商品成本"
            rows.append({"日期": date, "订单编号": order["订单编号"], "条目序号": number,
                         **item, "商品名称": name, "规格": spec, "标准商品或候选": standard,
                         "成本状态": status, "条目成本下限": lower * item["数量"] if lower is not None else None,
                         "条目成本上限": upper * item["数量"] if upper is not None else None,
                         "成本问题": issue})
    return pd.DataFrame(rows, columns=["日期", "订单编号", "条目序号", "商品描述", "单价", "数量", "商品名称", "规格", "标准商品或候选", "成本状态", "条目成本下限", "条目成本上限", "成本问题"])


def main(write_report=True):
    """write_report为布尔值；False仅返回收入表、商品成本表，不写报告。"""
    orders = classify_orders(load_reports("订单报表"))
    daily = load_reports("门店报表")
    promotion = pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="每日推广费用", header=3, dtype={"门店编码": "string"}).dropna(how="all")
    income = build_jd_daily_income(daily[["门店id", "日期", "有效订单", "营业额", "支出", "收入", "来源文件"]], promotion[["日期", "门店编码", "推广工具或项目", "实际消耗金额", "备注"]])
    costs = pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="商品成本", header=3).dropna(how="all")[COST_FIELDS]
    options = build_trial_options(costs, income["日期"].min(), income["日期"].max())
    items = build_item_costs(orders[["日期", "订单编号", "商品信息", "订单核对状态"]], costs, options)
    if not write_report:
        return income, items
    problems = items.loc[items["成本状态"].eq("待核验")]
    pending = problems.groupby(["商品名称", "标准商品或候选", "成本问题"], dropna=False).agg(条目数=("订单编号", "size"), 代表订单=("订单编号", "first")).reset_index()
    monthly = []
    for month, group in income.groupby(income["日期"].dt.strftime("%Y-%m")):
        valid = group["收入检查"].eq("通过").all()
        complete = len(group) == pd.Period(month).days_in_month
        monthly.append({"月份": month, "数据天数": len(group), "通过天数": group["收入检查"].eq("通过").sum(),
                        "日报收入": sum((decimal_amount(v) for v in group["收入"]), Decimal(0)) if valid else None,
                        "门店推广费用": group["门店推广费用"].sum() if valid else None,
                        "扣推广后收入（未扣成本）": group["扣推广后收入"].sum() if valid else None,
                        "期间状态": "完整月份" if complete else "非整月"})
    monthly = pd.DataFrame(monthly)
    packages = items.loc[items["成本状态"].eq("已确认套餐区间")]
    lines = ["# 京东收入推广及商品成本核对", "", "京东23429767；当前只核对6至8月，不更新网页。", "",
             "日报收入尚未扣门店推广，仅扣补充资料中23429767＋门店推广实际消耗一次；不加回充值，不再次扣日报支出。",
             "下表扣推广后收入尚未扣食材、包装成本，不是经营余额或净利润。九个普通商品别名已由用户确认适用于整个6至8月。", "",
             "## 每月收入与推广", "", table(monthly), "",
             "## 商品成本状态", "", table(items["成本状态"].value_counts().rename_axis("成本状态").reset_index(name="条目数")), "",
             "## 需要确认的商品别名", "", table(pending), "",
             "此表为空表示本次没有新的商品对应问题；未知名称仍不自动套用其他平台映射。", "",
             "## 已确认套餐条目成本区间", "", table(packages), "",
             "## 每日收入推广核对", "", table(income.drop(columns="来源文件")), "",
             "## 全部非取消商品成本追溯", "", table(items)]
    path = ROOT / "学习输出/京东收入推广及商品成本核对.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(monthly.to_string(index=False))
    print(items["成本状态"].value_counts().to_string())
    print(pending.to_string(index=False))
    print(path)
    return income, items


if __name__ == "__main__":
    main()
