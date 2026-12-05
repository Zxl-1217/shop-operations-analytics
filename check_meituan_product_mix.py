"""美团6、7月商品结构对比；不推断缺失选菜或分摊收入。"""

import pandas as pd

from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import assign_business_dates, summarize_orders
from check_meituan_package_bounds import BOUNDS
from check_meituan_balance import main as calculate_balances
from check_same_store_balance import calculation_signature
from shop_analytics.config import PROJECT_DIR
from inspect_jd_reports import table

KEYS = ["订单编号", "条目序号", "商品名称", "候选标准商品", "数量", "核对状态"]
SELF_SELECT = {"【单人餐】超级自选双拼", "【店家主推?】超级自选双拼"}


def build_mix(items, orders):
    """items：DataFrame，每订单商品条目一行，全部输入字段为KEYS列出的6项。
    已排除取消和确认未出餐订单，数量是该销售条目的购买数量，非套餐组件数量。
    orders：DataFrame，每成本纳入订单一行，全部字段：订单编号、经营归属日期。
    日期为Timestamp，已使用确认的预订单归属规则，不能重新用下单日替代。

    返回(条目表, 月度结构表, 分类表, 商品表)。
    条目表保留输入6字段，增加经营归属日期、月份、结构分类、分析商品、缺选菜。
    月度结构表字段：月份、成本订单数、商品条目数、购买单位数、每单购买单位数、
    含套餐订单数、含套餐订单占比、套餐购买单位数、缺选菜订单数、缺选菜订单占比。
    分类表字段：月份、结构分类、购买单位数、涉及订单数、涉及订单占比。
    商品表字段：月份、结构分类、分析商品、购买单位数、涉及订单数。
    占比分母均为成本订单数，0到1；各分类订单可重叠，不能相加当订单总数。
    套餐按已确认BOUNDS识别；自选双拼单独分类；其余饭类按标准名以饭结尾且
    非米饭归为单点饭类，其余归其他单点商品，不推定是额外加购或套餐组件。
    """
    data = items[KEYS].copy()
    base = orders[["订单编号", "经营归属日期"]].copy()
    if data.empty or base.empty or data[KEYS].isna().any().any() or base.isna().any().any():
        raise ValueError("商品或订单字段缺失")
    if data.duplicated(["订单编号", "条目序号"]).any() or base["订单编号"].duplicated().any():
        raise ValueError("条目或订单重复")
    if set(data["订单编号"]) != set(base["订单编号"]):
        raise ValueError("商品订单集合不一致")
    quantity = pd.to_numeric(data["数量"], errors="raise")
    if not (quantity.gt(0) & quantity.mod(1).eq(0)).all():
        raise ValueError("购买数量须为正整数")
    data["数量"] = quantity.astype(int)
    if not data["核对状态"].isin(["明细标准成本可计算", "缺选菜，保留已确认区间"]).all():
        raise ValueError("存在未确认商品")
    data = data.merge(base, on="订单编号", validate="many_to_one")
    data["月份"] = data["经营归属日期"].dt.strftime("%Y-%m")
    data["结构分类"] = "其他单点商品"
    rice = data["候选标准商品"].str.endswith("饭") & data["候选标准商品"].ne("米饭")
    data.loc[rice, "结构分类"] = "单点饭类"
    data.loc[data["商品名称"].isin(SELF_SELECT), "结构分类"] = "自选双拼饭"
    package = data["商品名称"].isin(BOUNDS)
    data.loc[package, "结构分类"] = "多品套餐"
    data["分析商品"] = data["候选标准商品"]
    data.loc[package, "分析商品"] = data.loc[package, "商品名称"].map(lambda name: BOUNDS[name][0])
    data["缺选菜"] = data["核对状态"].eq("缺选菜，保留已确认区间")
    if (data["缺选菜"] & ~package).any():
        raise ValueError("未知缺选菜套餐不能自动分类")
    summaries = []
    for month, group in data.groupby("月份"):
        n = group["订单编号"].nunique()
        packages = group.loc[group["结构分类"].eq("多品套餐")]
        unknown = group.loc[group["缺选菜"]]
        summaries.append({"月份": month, "成本订单数": n, "商品条目数": len(group),
                          "购买单位数": int(group["数量"].sum()), "每单购买单位数": group["数量"].sum()/n,
                          "含套餐订单数": packages["订单编号"].nunique(), "含套餐订单占比": packages["订单编号"].nunique()/n,
                          "套餐购买单位数": int(packages["数量"].sum()),
                          "缺选菜订单数": unknown["订单编号"].nunique(), "缺选菜订单占比": unknown["订单编号"].nunique()/n})
    monthly = pd.DataFrame(summaries)
    categories = data.groupby(["月份", "结构分类"], as_index=False).agg(购买单位数=("数量", "sum"), 涉及订单数=("订单编号", "nunique"))
    categories["涉及订单占比"] = categories["涉及订单数"] / categories["月份"].map(monthly.set_index("月份")["成本订单数"])
    products = data.groupby(["月份", "结构分类", "分析商品"], as_index=False).agg(购买单位数=("数量", "sum"), 涉及订单数=("订单编号", "nunique"))
    return data, monthly, categories, products


def main():
    """无参数；实时核验订单与日报，输出结构报告，返回月度表、分类表、商品表。
    上游表字段见check_meituan_item_rules及check_meituan_order_costs，裁剪后再传build_mix。
    所有份数为销售单位，不是用餐人数、实体小吃颗数，也不计算商品利润。
    """
    signature = calculation_signature()
    items, raw = read_items(write_report=False)
    order_costs = summarize_orders(items, raw[["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]])
    if not order_costs["订单成本检查"].isin(["明细标准成本", "含缺选菜区间"]).all():
        raise ValueError("上游订单成本未通过")
    assigned = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    orders = order_costs[["订单编号"]].merge(assigned[["订单编号", "经营归属日期"]], validate="one_to_one")
    orders = orders.loc[orders["经营归属日期"].between("2026-06-01", "2026-07-31")]
    selected = items.loc[items["订单编号"].isin(orders["订单编号"]), KEYS]
    detail, monthly, categories, products = build_mix(selected, orders)
    _, balances = calculate_balances(write_report=False)
    for month in ["2026-06", "2026-07"]:
        reference = balances.loc[balances["月份"].eq(month)]
        actual = monthly.loc[monthly["月份"].eq(month)]
        if len(reference) != 1 or len(actual) != 1 or reference.iloc[0]["月度状态"] != "完整月份":
            raise ValueError("缺少有效完整月份")
        if actual.iloc[0]["成本订单数"] != reference.iloc[0]["纳入成本订单数"]:
            raise ValueError("订单数与成本流程不一致")
        unknown_count = detail.loc[detail["月份"].eq(month) & detail["缺选菜"]].shape[0]
        if unknown_count != reference.iloc[0]["缺选菜套餐条目数"]:
            raise ValueError("缺选菜条目数未对平")
    comparison = products.pivot(index=["结构分类", "分析商品"], columns="月份", values="购买单位数").fillna(0).astype(int)
    comparison["购买单位数变化"] = comparison["2026-07"] - comparison["2026-06"]
    comparison = comparison.reset_index().sort_values("购买单位数变化")
    if signature != calculation_signature():
        raise ValueError("计算期间输入变化")
    def display(frame):
        result = frame.copy()
        for col in result:
            if "占比" in col:
                result[col] = result[col].map(lambda v: f"{v:.2%}")
            elif col == "每单购买单位数":
                result[col] = result[col].map(lambda v: f"{v:.4f}")
        return result
    lines = ["# 美团6至7月商品结构对比", "", "对象：美团33128323成本纳入订单，排除取消及已确认未出餐退款；按已确认经营归属日期统计。",
             "本表占比分母为成本订单数，与收入分析所用日报有效订单数不同；不把两种分母混用。", "",
             "## 月度结构", "", table(display(monthly)), "", "## 分类结构", "", table(display(categories)), "",
             "## 商品购买单位变化（全量）", "", table(comparison), "",
             "## 统计解释", "",
             "购买单位数=源商品条目的数量合计，套餐一份算一个销售单位，未拆成组件；一串丸子也算一个销售单位。因此每单单位数减少不等于餐量减少或包装盒减少。",
             "自选双拼是单份饭，不算多品套餐。普通和热销鳗鱼套餐按用户已确认规则合并；有选菜与缺选菜猪排套餐合并。其他商品以已确认标准名合并，不以标价计算收入。",
             "单点饭类采用标准名以饭结尾且不是米饭的可审计分类规则；其他单点商品含小吃、饮料、米饭和调味品，不认定都是额外加购。各分类涉及订单可以重叠，比例不可直接相加。",
             "商品变化列是总销量变化，同时受订单数量及结构影响，不能解释成同一顾客偏好改变。缺选菜套餐只统计可识别套餐份数，不推测其中小吃和饮料的实际销量。",
             "套餐占比变化不能直接证明其导致活动费用增加或包装费减少。尚未获得按商品可靠分摊的实收和活动费用，不输出商品利润排名。",
             "下一步结合活动规则调整日期、套餐价与包装费收费规则，核对结构变化与每单活动支出的关系。源数据未修改。", "",
             "## 商品月度明细", "", table(products)]
    path = PROJECT_DIR / "学习输出/美团6至7月商品结构对比.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(table(display(monthly)))
    print(table(display(categories)))
    print(table(comparison.head(8)))
    print(table(comparison.tail(8)))
    print(path)
    return monthly, categories, products


if __name__ == "__main__":
    main()
