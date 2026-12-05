"""8月末下滑背景核对：推广次数、全店人数和真实出餐各自保留口径。"""

from pathlib import Path
import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_dianjin_traffic import audit_traffic
from check_meituan_double_daily import main as load_sales

ROOT = Path(__file__).resolve().parent


def summarize_window(data, start, end):
    """data为每日合并DataFrame，全部所需字段：日期(Timestamp)、营业时段(str)、
    实际消耗金额、推广曝光量、推广进店量、曝光人数、入店人数、下单人数、
    真实出餐订单、双拼销售份数、含双拼订单。金额非负，次数人数为非负整数。
    start/end为包含首尾日期字符串。返回dict全部字段：天数、记录营业时段、
    日均点金花费、日均推广曝光次数、日均推广进店次数、推广进店率、单次推广
    进店成本、日均全店曝光人日、日均全店入店人日、日均全店下单人日、
    日均真实出餐订单、日均双拼份数、双拼订单占比、全店下单入店比值。
    次数不与人数相减，金额/次数按期间合计求比值；分母零返回None。
    """
    if data["日期"].isna().any() or data["日期"].duplicated().any():
        raise ValueError("日期缺失重复")
    group = data.loc[data["日期"].between(start, end)].sort_values("日期").copy()
    if group.empty or list(group["日期"]) != list(pd.date_range(start, end)):
        raise ValueError("期间日期不完整")
    fields = ["实际消耗金额", "推广曝光量", "推广进店量", "曝光人数", "入店人数", "下单人数", "真实出餐订单", "双拼销售份数", "含双拼订单"]
    for col in fields:
        group[col] = pd.to_numeric(group[col], errors="raise")
        if group[col].isna().any() or not group[col].ge(0).all() or group[col].isin([float('inf')]).any():
            raise ValueError(f"{col}无效")
        if col != "实际消耗金额" and not group[col].mod(1).eq(0).all():
            raise ValueError("次数或人数非整数")
    if group["营业时段"].isna().any():
        raise ValueError("营业时段缺失")
    totals = group[fields].sum()
    def ratio(a, b):
        return totals[a]/totals[b] if totals[b] else None
    days = len(group)
    return {"天数": days, "记录营业时段": "；".join(sorted(group["营业时段"].unique())),
        "日均点金花费": totals["实际消耗金额"]/days,
        "日均推广曝光次数": totals["推广曝光量"]/days,
        "日均推广进店次数": totals["推广进店量"]/days,
        "推广进店率": ratio("推广进店量", "推广曝光量"),
        "单次推广进店成本": ratio("实际消耗金额", "推广进店量"),
        "日均全店曝光人日": totals["曝光人数"]/days,
        "日均全店入店人日": totals["入店人数"]/days,
        "日均全店下单人日": totals["下单人数"]/days,
        "日均真实出餐订单": totals["真实出餐订单"]/days,
        "日均双拼份数": totals["双拼销售份数"]/days,
        "双拼订单占比": ratio("含双拼订单", "真实出餐订单"),
        "全店下单入店比值": ratio("下单人数", "入店人数")}


def main():
    """无参数；核验并合并三份来源，写独立报告；不修改源表或费用账本。"""
    sales, _ = load_sales()
    traffic, _ = audit_traffic(pd.read_excel(ROOT/"补充资料.xlsx", sheet_name="每日推广费用", header=3, dtype={"门店编码": str}))
    paths = sorted((ROOT/"源数据报表/2026-08/门店报表/美团外卖").glob("*按天.csv"))
    store = pd.concat([pd.read_csv(p, encoding="gb18030", dtype={"门店id": str}) for p in paths], ignore_index=True)
    if not store["门店id"].eq("33128323").all():
        raise ValueError("门店异常")
    store["日期"] = pd.to_datetime(store["日期"].astype(str), format="%Y%m%d")
    data = sales[["日期", "真实出餐订单", "双拼销售份数", "含双拼订单"]].merge(
        traffic[["日期", "实际消耗金额", "推广曝光量", "推广进店量"]], on="日期", how="left", validate="one_to_one").merge(
        store[["日期", "营业时段", "曝光人数", "入店人数", "下单人数"]], on="日期", how="left", validate="one_to_one")
    summary = pd.DataFrame([{"期间": label, **summarize_window(data, start, end)} for label, start, end in [
        ("8月25—27日（周二至四）", "2026-08-25", "2026-08-27"),
        ("8月28—31日（周五至一）", "2026-08-28", "2026-08-31")]])
    lines = ["# 8月28—31日下滑背景核对", "",
        "本次仅观察调价后的两段短期变化，星期构成不同，不能据此识别价格或推广因果。", "",
        "## 日均及期间比值", *markdown_table(summary.round(4)), "",
        "推广进店率、双拼订单占比及全店下单入店比值以小数表示；使用合计分子/合计分母，不平均每日比率。", "",
        "## 逐日来源", *markdown_table(data.loc[data["日期"].between("2026-08-21", "2026-08-31")]), "",
        "## 解释边界",
        "- 用户最新确认8月28—31日双拼正常售卖、客户端19.9元，无售罄、下架、临时关店或起送价、配送费、配送范围调整；此期间这些因素不再列为未知。",
        "- 用户确认减配送费优惠原为3元，8月18日16:39:20起调为3.5元，8月25日14:55:28起恢复3元（以后台修改时间为准）。这是优惠额度，不是平台配送服务费；无逐单核验不改写费用。",
        "- 25日含两种减配送费规则，原25—27日对比并非完全同价条件；26—31日恢复3元后未确认再次变更。商品涨价与配送优惠减少不能混为单一事件。",
        "- 点金是曝光/进店次数，全店是按日人数，不能相减推导自然流量，也不能计算点金成交率。",
        "- 全店下单人数可能包含绕过入店统计的路径；下单/入店只是统计比值。无法精确从流量中排除自刷访问。",
        "- 真实出餐订单与双拼销量已排除自刷、取消及确认未出餐退款。",
        "- 次数稳定不能证明推广流量质量稳定，当前无归因成交、流量渠道或商品浏览数据。",
        "- 原花费字段即实际消耗，9月抵用券不混入8月；没有重复追加推广费用。",
        "- 推广进店稳定而成交减少，结合用户确认，应优先逐单核对顾客价格及减配送费优惠、流量质量；不能仅凭这些观察直接归因于涨价。"]
    path = ROOT/"学习输出/8月28至31日下滑背景核对.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(summary.to_string(index=False))
    print(path)
    return data, summary


if __name__ == "__main__":
    main()
