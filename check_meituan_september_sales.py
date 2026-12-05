"""美团8至9月商品销量与9月事件分段，不将销量占比称为转化率。"""
from pathlib import Path
import pandas as pd
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import assign_business_dates
from shop_analytics.meituan_exclusions import exclusion_reasons
from check_meituan_campaign import TARGETS
from check_meituan_balance import markdown_table
from check_same_store_balance import calculation_signature

ROOT = Path(__file__).resolve().parent
GROUPS = ["超级自选双拼", "猪排套餐", "鳗鱼套餐", "双人餐"]
PERIODS = [
    ("8月全月", "2026-08-01", "2026-08-31"),
    ("9月全月", "2026-09-01", "2026-09-30"),
    ("退出前", "2026-09-01", "2026-09-10"),
    ("退出过渡日", "2026-09-11", "2026-09-11"),
    ("退出后调价前", "2026-09-12", "2026-09-24"),
    ("确认歇业", "2026-09-25", "2026-09-26"),
    ("调价混合日", "2026-09-27", "2026-09-27"),
    ("调价后完整日", "2026-09-28", "2026-09-30"),
    ("星期匹配前期", "2026-09-04", "2026-09-10"),
    ("星期匹配后期", "2026-09-18", "2026-09-24"),
]


def summarize(items, orders, periods):
    """items为商品条目DataFrame，必需全部字段：订单编号、条目序号、商品名称、
    数量（正整数）；orders为已剔除取消、自刷和未出餐的订单DataFrame，必需字段：
    订单编号（唯一）、经营归属日期（Timestamp）。两表订单集合须相同。
    periods为(阶段名称,开始日期,结束日期)列表，两端包含，日期字符串YYYY-MM-DD。
    返回(阶段表,商品表,条目表)。阶段表全部字段：阶段、天数、订单数、日均订单、
    含四款订单、含四款占比、不含四款订单。商品表全部字段：阶段、商品组、份数、
    日均份数、涉及订单、订单占比。条目表保留四个输入字段，加经营归属日期、商品组。
    不拆套餐组件；商品组涉及订单可重叠，四款合计按订单去重。日均为窗口日历日均。
    """
    data = items[["订单编号", "条目序号", "商品名称", "数量"]].copy()
    base = orders[["订单编号", "经营归属日期"]].copy()
    if data.isna().any().any() or base.isna().any().any() or base["订单编号"].duplicated().any() or data.duplicated(["订单编号", "条目序号"]).any():
        raise ValueError("条目或订单缺失重复")
    if set(data["订单编号"]) != set(base["订单编号"]):
        raise ValueError("订单覆盖不一致")
    data["数量"] = pd.to_numeric(data["数量"], errors="raise")
    if not (data["数量"].gt(0) & data["数量"].mod(1).eq(0)).all():
        raise ValueError("商品数量须为正整数")
    data = data.merge(base, on="订单编号", validate="many_to_one")
    data["商品组"] = data["商品名称"].map(lambda n: TARGETS[n][0] if n in TARGETS else "其他商品")
    totals, products = [], []
    for label, start, end in periods:
        days = len(pd.date_range(start, end))
        if days <= 0:
            raise ValueError("窗口日期错误")
        selected = data.loc[data["经营归属日期"].between(start, end)]
        n = len(base.loc[base["经营归属日期"].between(start, end)])
        four = selected.loc[selected["商品组"].isin(GROUPS), "订单编号"].nunique()
        totals.append({"阶段": label, "天数": days, "订单数": n, "日均订单": n/days,
                       "含四款订单": four, "含四款占比": four/n if n else None, "不含四款订单": n-four})
        for group in GROUPS+["其他商品"]:
            part = selected.loc[selected["商品组"].eq(group)]
            quantity, count = int(part["数量"].sum()), part["订单编号"].nunique()
            products.append({"阶段": label, "商品组": group, "份数": quantity, "日均份数": quantity/days,
                             "涉及订单": count, "订单占比": count/n if n else None})
    return pd.DataFrame(totals), pd.DataFrame(products), data


def main():
    """无参数。读取已核验条目与原订单，输出独立报告，返回阶段表与商品表。
    下单时间仅用于三款商品精确调价分段；月度统计用已确认经营归属日期。
    不修改原账、不猜测券后价格、补贴或缺失选菜。
    """
    signature = calculation_signature()
    items, raw = read_items(False)
    assigned = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    base = assigned.loc[assigned["订单状态"].eq("已完成") & exclusion_reasons(assigned).eq("")]
    base = base.loc[base["经营归属日期"].between("2026-08-01", "2026-09-30")]
    totals, products, detail = summarize(items.loc[items["订单编号"].isin(base["订单编号"])], base, PERIODS)
    if totals.iloc[0]["订单数"] != 550 or totals.iloc[1]["订单数"] != 247:
        raise ValueError("月度订单数与上一轮核对不一致，需重算基准")
    first = products.loc[products["阶段"].eq("8月全月")].set_index("商品组")
    second = products.loc[products["阶段"].eq("9月全月")].set_index("商品组")
    comparison = pd.DataFrame({"8月份数": first["份数"], "9月份数": second["份数"],
        "份数变化": second["份数"]-first["份数"], "8月订单占比": first["订单占比"],
        "9月订单占比": second["订单占比"], "8月涉及订单": first["涉及订单"], "9月涉及订单": second["涉及订单"]}).reset_index()
    day_periods = [(d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d")) for d in pd.date_range("2026-09-01", "2026-09-30")]
    daily, _, _ = summarize(items.loc[items["订单编号"].isin(base["订单编号"])], base, day_periods)
    times = raw.set_index("订单编号")["下单时间"]
    detail["下单时间"] = pd.to_datetime(detail["订单编号"].map(times), errors="raise")
    cutoffs = {"超级自选双拼": "2026-09-27 10:47:28", "猪排套餐": "2026-09-27 10:47:52", "鳗鱼套餐": "2026-09-27 10:48:18"}
    boundary = []
    for name, cutoff in cutoffs.items():
        same_day = detail.loc[detail["商品组"].eq(name) & detail["经营归属日期"].eq(pd.Timestamp("2026-09-27"))]
        for label, mask in [("调价前", same_day["下单时间"].lt(cutoff)), ("调价时刻起", same_day["下单时间"].ge(cutoff))]:
            part = same_day.loc[mask]
            boundary.append({"商品组": name, "边界": cutoff, "时段": label, "份数": int(part["数量"].sum()), "订单数": part["订单编号"].nunique()})
    lines = ["# 美团9月销量流失分段核对", "",
        "真实出餐订单：8月550笔、9月247笔；剔除取消、自刷及确认未出餐。日均使用各窗口日历天数。", "",
        "## 8月至9月商品变化", *markdown_table(comparison.round(4)), "",
        "## 9月分阶段及星期匹配窗口", *markdown_table(totals.round(4)), "",
        "含四款订单与不含四款订单互斥，可相加；各商品涉及订单可以重叠，不能直接相加解释303笔减少。其他商品份数不代表其他主食销量。", "",
        "## 各阶段商品销量", *markdown_table(products.round(4)), "",
        "## 9月27日精确时刻", *markdown_table(pd.DataFrame(boundary)), "",
        "## 每日订单", *markdown_table(daily.round(4)), "",
        "## 限制",
        "- 9月11日退出时刻未知，单列过渡日；25、26日歇业不混入退出后调价前窗口；27日按三款各自时刻核对，28至30日才是共同完整调价后窗口。",
        "- 9月4至10日与18至24日都是周五至周四，匹配星期构成但不是随机对照，仍受推广、客群、季节等影响。",
        "- 9月退出前已包含8月取消部分补贴后的价格，不将此窗口称为所有商品有补贴期。",
        "- 这里只统计购买，不把商品标价当顾客实付；平台券按订单原文待后续分析，未据标价推断涨价幅度或优惠承担。",
        "- 商品订单占比不是浏览后转化率。9月27日后仅短窗口，不能证明价格调整导致销量变化。",
        "## 商品条目追溯", *markdown_table(detail.sort_values(["经营归属日期", "订单编号", "条目序号"]))]
    if signature != calculation_signature():
        raise ValueError("输入在计算期间变化")
    path = ROOT/"学习输出/美团9月销量流失分段核对.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(comparison.round(4).to_string(index=False))
    print(totals.round(4).to_string(index=False))
    print(products.loc[~products["阶段"].isin(["8月全月", "9月全月"])].round(4).to_string(index=False))
    print(pd.DataFrame(boundary).to_string(index=False))
    print(path)
    return totals, products


if __name__ == "__main__":
    main()
