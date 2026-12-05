"""超级自选双拼8月逐日走势，24日为价格混合日。"""

from pathlib import Path
import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import assign_business_dates
from check_meituan_repriced_sales import summarize_sales
from shop_analytics.meituan_exclusions import exclusion_reasons

ROOT = Path(__file__).resolve().parent


def build_daily(detail, orders, calendar):
    """detail为已核验商品明细DataFrame，使用订单编号、经营归属日期(Timestamp)、
    商品组(str)、数量(正整数)四列，允许同订单多个条目；其他列忽略。
    orders为真实出餐订单DataFrame，字段订单编号(唯一)、经营归属日期。
    calendar为已核验门店日报的DatetimeIndex，须完整覆盖8月1日至31日，
    因此无订单日可明确记0；不是因明细缺失而补0。
    返回每日一行，全部字段：日期、星期、真实出餐订单、双拼销售份数、
    含双拼订单、订单占比、近7日双拼份数、近7日含双拼订单、近7日出餐订单、
    近7日订单占比、价格阶段。占比零分母为NaN，前六天滚动值NaN。
    """
    expected = pd.date_range("2026-08-01", "2026-08-31")
    if list(sorted(calendar)) != list(expected):
        raise ValueError("8月日报日期缺失或重复")
    if orders["订单编号"].duplicated().any() or orders[["订单编号", "经营归属日期"]].isna().any().any():
        raise ValueError("订单编号或归属日期异常")
    if set(detail["订单编号"]) != set(orders["订单编号"]):
        raise ValueError("明细订单集合不一致")
    mapping = orders.set_index("订单编号")["经营归属日期"]
    if not detail["经营归属日期"].eq(detail["订单编号"].map(mapping)).all():
        raise ValueError("明细归属日期不一致")
    if not orders["经营归属日期"].isin(expected).all():
        raise ValueError("订单超出8月")
    qty = pd.to_numeric(detail["数量"], errors="raise")
    if not (qty.gt(0) & qty.mod(1).eq(0)).all():
        raise ValueError("商品数量无效")
    target = detail.loc[detail["商品组"].eq("超级自选双拼")].copy()
    target["数量"] = qty.loc[target.index]
    daily = pd.DataFrame(index=expected)
    daily["真实出餐订单"] = orders.groupby("经营归属日期").size().reindex(expected, fill_value=0)
    daily["双拼销售份数"] = target.groupby("经营归属日期")["数量"].sum().reindex(expected, fill_value=0)
    daily["含双拼订单"] = target.groupby("经营归属日期")["订单编号"].nunique().reindex(expected, fill_value=0)
    daily["订单占比"] = daily["含双拼订单"]/daily["真实出餐订单"].replace(0, float('nan'))
    for source, dest in [("双拼销售份数", "近7日双拼份数"), ("含双拼订单", "近7日含双拼订单"), ("真实出餐订单", "近7日出餐订单")]:
        daily[dest] = daily[source].rolling(7, min_periods=7).sum()
    daily["近7日订单占比"] = daily["近7日含双拼订单"]/daily["近7日出餐订单"].replace(0, float('nan'))
    daily = daily.rename_axis("日期").reset_index()
    daily.insert(1, "星期", daily["日期"].dt.dayofweek.map(dict(enumerate(["一", "二", "三", "四", "五", "六", "日"]))))
    daily["价格阶段"] = daily["日期"].map(lambda d: "调价前" if d.day < 24 else "24日12:13:46调价，混合日" if d.day == 24 else "调价后完整日")
    return daily


def main():
    """无参数；读取核验订单、商品及8月日报，输出Markdown，不改原始数据。"""
    items, raw = read_items(False)
    assigned = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    orders = assigned.loc[assigned["订单状态"].eq("已完成") & exclusion_reasons(assigned).eq("") & assigned["经营归属日期"].between("2026-08-01", "2026-08-31"), ["订单编号", "经营归属日期"]]
    _, detail = summarize_sales(items.loc[items["订单编号"].isin(orders["订单编号"])], orders)
    paths = sorted((ROOT/"源数据报表/2026-08/门店报表/美团外卖").glob("*按天.csv"))
    store = pd.concat([pd.read_csv(p, encoding="gb18030", dtype={"门店id": str}) for p in paths])
    if not store["门店id"].eq("33128323").all():
        raise ValueError("日报门店不符")
    calendar = pd.DatetimeIndex(pd.to_datetime(store["日期"].astype(str), format="%Y%m%d"))
    daily = build_daily(detail, orders, calendar)
    summaries = []
    for label, start, end in [("较早背景", 1, 13), ("原前期窗口", 14, 20), ("临近调价前", 21, 23), ("调价混合日", 24, 24), ("调价后完整七天", 25, 31)]:
        group = daily.loc[daily["日期"].dt.day.between(start, end)]
        n, count, units = [int(group[c].sum()) for c in ["真实出餐订单", "含双拼订单", "双拼销售份数"]]
        summaries.append({"阶段": label, "日期范围": f"8月{start}—{end}日", "天数": len(group),
                          "真实出餐订单": n, "双拼销售份数": units, "日均双拼份数": units/len(group),
                          "含双拼订单": count, "订单占比": count/n if n else None})
    summary = pd.DataFrame(summaries)
    shown, days = summary.copy(), daily.copy()
    for frame in [shown, days]:
        for col in [c for c in frame if "占比" in c]:
            frame[col] = frame[col].map(lambda v: f"{v:.2%}" if pd.notna(v) else "不可计算")
    lines = ["# 超级自选双拼8月逐日销量走势", "",
        "仅统计真实出餐，排除自刷、取消及确认未出餐退款。两种双拼名称别名沿用已确认映射。", "",
        "## 分段观察", *markdown_table(shown.round({"日均双拼份数": 4})), "",
        "各段天数不同，仅可对比日均和订单占比，不将13天、3天总销量直接与7天总销量比较。临近调价前21—23日样本较短且星期构成不同。", "",
        "## 逐日及连续七日", *markdown_table(days), "",
        "近7日为包含当天的连续七个日历日，比例由七天含双拼订单合计/出餐订单合计得到，不平均每天比率。24—30日的滚动窗口混合调价前后，仅31日窗口全部为调价后完整日。", "",
        "## 解释边界",
        "- 新增用户确认：减配送费优惠8月18日16:39:20从3元调至3.5元，25日14:55:28恢复3元（以后台修改时间为准）。25日配送优惠混合，商品价格阶段不等于所有优惠都相同。28—31日正常售卖19.9元，无售罄下架、临时关店或起送价、配送费、范围变化。",
        "- 用户确认8月24日12:13:46起双拼平台2元补贴退出、基础售价17.9升19.9元；24日单列，未将整天归入调价后。",
        "- 日期沿用已确认经营归属规则，不从单日销量反推确切时刻的价格弹性。",
        "- 每单可买多份，份数和涉及订单分别列出。订单占比不是商品浏览转化率。",
        "- 对照前期14—20日与后期25—31日各完整七天；21—23日仅作为此前是否已下降的辅助线索。",
        "- 单日波动和短样本不能确证变点或因果；同时有赏金推广关闭、其他套餐调价和客群变化。",
        "- 无商品级浏览人群与渠道数据，不能确认多少订单是因为涨价流失；不据此直接建议恢复低价。"]
    path = ROOT/"学习输出/超级自选双拼8月逐日销量走势.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(shown.to_string(index=False))
    print(days.loc[days["日期"].dt.day.ge(14)].to_string(index=False))
    print(path)
    return daily, summary


if __name__ == "__main__":
    main()
