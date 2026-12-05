"""订单成本区间汇总及每日数量对账，不改正式月度余额。"""

from decimal import Decimal
from pathlib import Path
import pandas as pd

from check_meituan_item_rules import main as check_items
from check_meituan_package_bounds import build_missing_package_bounds
from shop_analytics.meituan import build_meituan_daily_income
from shop_analytics.meituan_exclusions import exclusion_reasons

ROOT = Path(__file__).resolve().parent
CONFIRMED_BUSINESS_DATES = {
    "ID:4102193813925073935": ("20260702", "2026-07-03"),
    "ID:2202207254026730952": ("20260711", "2026-07-12"),
    "ID:2502259170315278753": ("20260816", "2026-08-17"),
    "ID:2302261851961472065": ("20260818", "2026-08-19"),
}


def assign_business_dates(orders):
    """orders为美团单店精简订单表，每行一笔订单，全部输入字段：
    门店id、订单编号、日期(YYYYMMDD)、订单状态、是否预订单、完成时间。
    返回保留上述字段，新增经营归属日期(Timestamp)、日期归属依据(文本)。
    默认归属原日期；仅四笔用户确认订单按指定且与完成时间一致的日期调整。
    是否预订单只保留作审计，不据此广泛挪日；原始日期和标记不改动。
    """
    required = ["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]
    result = orders[required].copy()
    if result["订单编号"].isna().any() or result["订单编号"].duplicated().any():
        raise ValueError("订单编号缺失或重复")
    if not result["门店id"].eq("33128323").all():
        raise ValueError("日期确认仅适用于美团33128323")
    result["经营归属日期"] = pd.to_datetime(result["日期"], format="%Y%m%d", errors="raise")
    if result["经营归属日期"].isna().any():
        raise ValueError("订单日期缺失")
    result["日期归属依据"] = "原订单日期"
    for number, (original, target) in CONFIRMED_BUSINESS_DATES.items():
        mask = result["订单编号"].eq(number)
        if not mask.any():
            continue
        row = result.loc[mask].iloc[0]
        completed = pd.to_datetime(row["完成时间"], errors="raise")
        if row["日期"] != original or row["订单状态"] != "已完成" or pd.isna(completed) or completed.normalize() != pd.Timestamp(target):
            raise ValueError(f"订单与用户确认的归属依据不符：{number}")
        result.loc[mask, "经营归属日期"] = pd.Timestamp(target)
        result.loc[mask, "日期归属依据"] = "用户确认预订单，归属完成日；保留原预订单标记"
    return result


def summarize_orders(items, orders):
    """参数均为DataFrame；本函数仅支持已核验为美团33128323的单店数据。

    items：check_meituan_item_rules.main(False)返回的条目表，每行一个已完成
    商品条目。全部字段为日期、订单编号、订单状态、商品描述、商品名称、规格、
    选项原文、数量、单价、来源文件、条目序号、候选标准商品、核对状态、问题、
    条目标准成本。标准成本已乘购买数量，不再次乘算。
    orders：传入源订单表的以下精简字段，每行一笔订单：订单编号、日期、
    订单状态、是否部分退款、是否全额退款。日期格式YYYYMMDD。

    返回每行一笔纳入成本的已完成订单（排除已取消和七笔确认未出餐），
    保留上述5字段，并增加商品条目数、区间条目数、
    已计标准成本、订单成本下限、订单成本上限、订单成本检查。
    日期转换为Timestamp；金额为Decimal。未知条目不按零处理，退款待核验。
    """
    columns = ["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]
    base = orders[columns].copy()
    if base[columns].isna().any().any() or base["订单编号"].duplicated().any():
        raise ValueError("订单字段缺失或编号重复")
    base = base.loc[base["订单状态"].eq("已完成") & exclusion_reasons(base).eq("")].copy()
    items = items.loc[exclusion_reasons(items).eq("")].copy()
    if items.duplicated(["订单编号", "条目序号"]).any():
        raise ValueError("商品条目重复")
    if not set(items["订单编号"]).issubset(set(base["订单编号"])):
        raise ValueError("商品条目不属于已完成订单")
    bounds = build_missing_package_bounds(items).set_index(["订单编号", "条目序号"])
    # 缺选菜函数按传入行顺序重建序号；要求原条目顺序一致，禁止错配。
    records = []
    for number, group in items.groupby("订单编号", sort=False):
        if group["条目序号"].tolist() != list(range(1, len(group) + 1)):
            raise ValueError("商品条目顺序不完整")
        fixed, lower, upper, count = Decimal(0), Decimal(0), Decimal(0), 0
        valid = True
        for _, row in group.iterrows():
            key = (number, row["条目序号"])
            if row["核对状态"] == "明细标准成本可计算":
                value = Decimal(str(row["条目标准成本"]))
                if not value.is_finite() or value < 0:
                    raise ValueError("条目成本无效")
                fixed += value
                lower += value
                upper += value
            elif row["核对状态"] == "缺选菜，保留已确认区间" and key in bounds.index:
                count += 1
                lower += bounds.loc[key, "条目成本下限"]
                upper += bounds.loc[key, "条目成本上限"]
            else:
                valid = False
        records.append({"订单编号": number, "商品条目数": len(group), "区间条目数": count,
                        "已计标准成本": fixed, "订单成本下限": lower if valid else None,
                        "订单成本上限": upper if valid else None,
                        "订单成本检查": ("含缺选菜区间" if count else "明细标准成本") if valid else "待核验：条目成本不完整"})
    summary = pd.DataFrame(records, columns=["订单编号", "商品条目数", "区间条目数", "已计标准成本", "订单成本下限", "订单成本上限", "订单成本检查"])
    result = base.merge(summary, on="订单编号", how="left", validate="one_to_one")
    result.loc[result["商品条目数"].isna(), "订单成本检查"] = "待核验：缺商品条目"
    refund = result["是否部分退款"].ne("否") | result["是否全额退款"].ne("否")
    result.loc[refund, "订单成本检查"] = "待核验：退款与实际出餐"
    result.loc[refund, ["订单成本下限", "订单成本上限"]] = None
    result["日期"] = pd.to_datetime(result["日期"], format="%Y%m%d", errors="raise")
    return result


def reconcile_counts(daily, orders):
    """daily：日期、有效订单、收入处理依据三列，每行门店报表一天。
    orders：日期、订单状态两列，包含已完成与已取消，每行一笔已去重订单。
    返回日期、有效订单、收入处理依据、下载订单数、已完成订单数、来源匹配、
    订单数差额、数量检查；外连接保留无日报日期，不把报表缺失填成零。
    """
    data = daily[["日期", "有效订单", "收入处理依据"]].copy()
    if data["日期"].duplicated().any():
        raise ValueError("门店日报日期重复")
    zero = data["日期"].isin(pd.to_datetime(["2026-06-21", "2026-09-25", "2026-09-26"])) & data["收入处理依据"].str.contains("用户确认", na=False)
    data.loc[zero & data["有效订单"].isna(), "有效订单"] = 0
    counts = orders.copy()
    counts["日期"] = pd.to_datetime(counts["日期"], format="%Y%m%d")
    counts["已完成"] = counts["订单状态"].eq("已完成").astype(int)
    counts = counts.groupby("日期", as_index=False).agg(下载订单数=("订单状态", "size"), 已完成订单数=("已完成", "sum"))
    result = data.merge(counts, on="日期", how="outer", validate="one_to_one", indicator="来源匹配")
    no_order = result["来源匹配"].eq("left_only")
    result.loc[no_order, ["下载订单数", "已完成订单数"]] = 0
    result["订单数差额"] = result["已完成订单数"] - result["有效订单"]
    result["数量检查"] = "待核验：数量不一致或字段缺失"
    result.loc[result["订单数差额"].eq(0), "数量检查"] = "通过"
    result.loc[no_order & result["有效订单"].eq(0), "数量检查"] = "零单一致"
    result.loc[result["来源匹配"].eq("right_only"), "数量检查"] = "待补门店日报"
    return result.sort_values("日期")


def main():
    items, raw = check_items(write_report=False)
    excluded = raw.loc[exclusion_reasons(raw).ne(""), ["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]].copy()
    excluded["排除依据"] = exclusion_reasons(excluded)
    orders = summarize_orders(items, raw[["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]])
    assigned = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    orders = orders.merge(assigned[["订单编号", "经营归属日期", "日期归属依据"]], on="订单编号", how="left", validate="one_to_one")
    daily = build_meituan_daily_income(sorted((ROOT / "源数据报表").glob("*/门店报表/美团外卖/*按天.csv")), ROOT / "补充资料.xlsx", ROOT / "美团外卖推广充值记录.xlsx")
    count_input = assigned[["经营归属日期", "订单状态"]].rename(columns={"经营归属日期": "日期"})
    count_input["日期"] = count_input["日期"].dt.strftime("%Y%m%d")
    counts = reconcile_counts(daily[["日期", "有效订单", "收入处理依据"]], count_input)
    excluded_completed = assigned.loc[assigned["订单状态"].eq("已完成") & exclusion_reasons(assigned).ne("")].groupby("经营归属日期").size()
    counts["已完成但成本排除数"] = counts["日期"].map(excluded_completed).fillna(0).astype(int)
    counts["纳入成本订单数"] = counts["已完成订单数"] - counts["已完成但成本排除数"]
    print("\n成本排除记录：")
    print(excluded["排除依据"].value_counts().to_string())
    print("\n订单成本汇总：", len(orders))
    print(orders["订单成本检查"].value_counts().to_string())
    print("\n每日数量对账：")
    print(counts["数量检查"].value_counts().to_string())
    exceptions = counts.loc[~counts["数量检查"].isin(["通过", "零单一致"])]
    print(exceptions.to_string(index=False))
    refund_details = raw.loc[raw["订单状态"].eq("已完成") & exclusion_reasons(raw).eq("") & (raw["是否部分退款"].ne("否") | raw["是否全额退款"].ne("否")), ["订单编号", "日期", "是否部分退款", "是否全额退款", "商品信息"]]
    timing = assigned.loc[assigned["日期归属依据"].ne("原订单日期")]
    lines = ["# 美团订单成本与数量对账", "", "金额为标准估算成本或合法选择区间，非实际成本；未计算收入或利润，未写入正式月度结果。",
             "已取消及七笔用户确认未出餐订单不计成本。对账仍使用平台原始已完成订单数，业务排除另外披露；不从门店收入再次扣退款。",
             "零条目、退款、未识别成本不得当零成本；9月只含已下载订单。商品原价金额口径仍待核对。", "",
             "## 状态", "", "```text", orders["订单成本检查"].value_counts().to_string(), "", counts["数量检查"].value_counts().to_string(), "```", "",
             "## 数量对账异常", "", "```text", exceptions.to_string(index=False), "```", "",
             "数量对账采用经营归属日期；下表同时保留原日期。成本有效期仍按原条目日期核验，当前四笔均未跨成本版本；后续日汇总应使用经营归属日期。", "",
             "## 订单成本明细", "", "|订单编号|原日期|经营归属日期|商品条目数|区间条目数|已计标准成本|成本下限|成本上限|检查|", "|---|---|---|---:|---:|---:|---:|---:|---|"]
    for _, row in orders.iterrows():
        values = [row[c] for c in ["订单编号","日期","经营归属日期","商品条目数","区间条目数","已计标准成本","订单成本下限","订单成本上限","订单成本检查"]]
        lines.append("|" + "|".join("待核验" if pd.isna(v) else str(v) for v in values) + "|")
    lines += ["", "## 退款订单待核验", "", "需要确认是否实际出餐、退款涉及哪些商品；退款不自动等于食材成本为零。", "", "```text", refund_details.to_string(index=False), "```", "",
              "## 用户确认的经营归属调整", "", "仅四笔已确认订单归属完成日，不泛化为所有订单按完成日统计；其中三笔原始预订单标记为否，原值保留。", "", "```text", timing.to_string(index=False), "```"]
    lines += ["", "## 成本排除审计", "", "原始状态、退款标记保留；原部分退款标记与用户全退说明不同，不覆盖源值。", "", "```text", excluded.to_string(index=False), "```", "",
              "## 每日平台对账及成本纳入数量", "", "```text", counts.to_string(index=False), "```"]
    path = ROOT / "学习输出/美团订单成本与数量对账.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
