"""按可见商品及数量比较完整订单组合，不推断套餐缺失选项。"""

from decimal import Decimal as D
from pathlib import Path

import pandas as pd

from check_meituan_balance import main as load_daily, markdown_table
from check_meituan_item_rules import main as read_items
from check_meituan_package_bounds import BOUNDS
from check_meituan_promotion_change import PERIODS, summarize_period
from check_meituan_receivable_drivers import summarize_receivable
from check_meituan_settlement import main as load_ledger


def basket_labels(items):
    """items为每商品条目一行的DataFrame，全部必需字段：
    订单编号(str)、条目序号、商品名称(str)、候选标准商品(str)、数量(正整数)、
    核对状态(str)。允许其他列但不使用。
    返回每订单一行：订单编号、可见组合(tuple，元素为商品标签/数量二元组)、
    组合说明(str)、含缺选菜(bool)、购买单位数(int)。标准名合并别名；套餐按
    已确认BOUNDS名称归并。缺选菜加标记，不等同于完整选项匹配。
    """
    fields = ["订单编号", "条目序号", "商品名称", "候选标准商品", "数量", "核对状态"]
    data = items[fields].copy()
    if data[fields].isna().any().any() or data.duplicated(["订单编号", "条目序号"]).any():
        raise ValueError("商品关键字段缺失或条目重复")
    data["数量"] = pd.to_numeric(data["数量"], errors="raise")
    if not (data["数量"].gt(0) & data["数量"].mod(1).eq(0)).all():
        raise ValueError("商品数量须为正整数")
    if not data["核对状态"].isin(["明细标准成本可计算", "缺选菜，保留已确认区间"]).all():
        raise ValueError("商品尚未确认")
    rows = []
    for order, group in data.groupby("订单编号"):
        quantities, unknown = {}, False
        for _, row in group.iterrows():
            name = BOUNDS[row["商品名称"]][0] if row["商品名称"] in BOUNDS else row["候选标准商品"]
            missing = row["核对状态"] == "缺选菜，保留已确认区间"
            name += "（选菜未知）" if missing else ""
            unknown |= missing
            quantities[name] = quantities.get(name, 0) + int(row["数量"])
        key = tuple(sorted(quantities.items()))
        rows.append({"订单编号": order, "可见组合": key,
                     "组合说明": " + ".join(f"{name} × {qty}" for name, qty in key),
                     "含缺选菜": unknown, "购买单位数": sum(quantities.values())})
    return pd.DataFrame(rows)


def compare_groups(orders):
    """orders为每账单外卖订单一行的DataFrame，全部必需字段：
    订单编号(str，唯一)、阶段(str：关闭前/关闭后)、组合说明(str)、
    商家应收款(Decimal)。返回(组合对照表,贡献汇总表)。
    对照字段：组合说明、前订单数、后订单数、前占比、后占比、前每单应收、
    后每单应收、组内变化贡献、结构变化贡献、单期组合贡献。
    贡献汇总字段：项目、每单变化贡献。占比分母为各期完整账单外卖订单数。
    共同组采用对称分解：均值占比×组内应收变化、均值应收×占比变化；
    单期组无反事实均值，单独保留其加权应收增减，不称为纯结构效果。
    """
    cols = ["订单编号", "阶段", "组合说明", "商家应收款"]
    if orders[cols].isna().any().any() or orders["订单编号"].duplicated().any():
        raise ValueError("订单缺失或重复")
    if set(orders["阶段"]) != {"关闭前", "关闭后"}:
        raise ValueError("需要两个完整阶段")
    groups = {}
    for stage, part in orders.groupby("阶段"):
        groups[stage] = {name: (len(g), D(len(g))/D(len(part)), sum(g["商家应收款"])/D(len(g)))
                         for name, g in part.groupby("组合说明")}
    rows = []
    for name in sorted(set(groups["关闭前"]) | set(groups["关闭后"])):
        n0, p0, m0 = groups["关闭前"].get(name, (0, D(0), None))
        n1, p1, m1 = groups["关闭后"].get(name, (0, D(0), None))
        within = structure = unique = D(0)
        if n0 and n1:
            within = (p0+p1)/2*(m1-m0)
            structure = (m0+m1)/2*(p1-p0)
        else:
            unique = p1*(m1 or D(0))-p0*(m0 or D(0))
        rows.append({"组合说明": name, "前订单数": n0, "后订单数": n1,
                     "前占比": p0, "后占比": p1, "前每单应收": m0, "后每单应收": m1,
                     "组内变化贡献": within, "结构变化贡献": structure, "单期组合贡献": unique})
    result = pd.DataFrame(rows)
    summary = pd.DataFrame([{"项目": col, "每单变化贡献": sum(result[col])}
                            for col in ["组内变化贡献", "结构变化贡献", "单期组合贡献"]])
    means = {stage: sum(g["商家应收款"])/D(len(g)) for stage, g in orders.groupby("阶段")}
    if abs(sum(summary["每单变化贡献"])-(means["关闭后"]-means["关闭前"])) > D("0.000001"):
        raise ValueError("组合分解未对平")
    return result, summary


def main():
    """无参数；核验账单、读取商品，写Markdown，返回组合表与贡献表。"""
    daily, _ = load_daily(False)
    ledger, _, _ = load_ledger(False)
    items, _ = read_items(False)
    labels = basket_labels(items)
    selected, audits = [], []
    for stage, start, end in [PERIODS[0], PERIODS[2]]:
        period = summarize_period(daily, start, end)
        _, audit = summarize_receivable(ledger, start, end, period["有效订单"])
        if audit["账单外卖订单数"] != audit["日报有效订单"]:
            raise ValueError("账单与日报分母不一致，不可直接比较组合均值")
        data = ledger.loc[ledger["交易类型"].eq("外卖订单") & ledger["账单日期"].between(start, end),
                          ["订单编号", "账单日期", "商家应收款"]].merge(labels, on="订单编号", how="left", validate="one_to_one", indicator=True)
        missing = data["_merge"].eq("left_only")
        data.loc[missing, "组合说明"] = "未纳入商品成本明细的账单订单（单列）"
        data["阶段"] = stage
        if sum(data["商家应收款"]) != audit["账单应收合计"]:
            raise ValueError("合并商品后应收变动")
        audits.append({"阶段": stage, "订单数": len(data), "未匹配商品订单": int(missing.sum()),
                       "缺选菜订单": int(data["含缺选菜"].eq(True).sum()), "应收合计": sum(data["商家应收款"])})
        selected.append(data)
    orders = pd.concat(selected, ignore_index=True)
    comparison, summary = compare_groups(orders)
    shared = comparison.loc[comparison["前订单数"].gt(0) & comparison["后订单数"].gt(0)].sort_values("前订单数", ascending=False)
    lines = ["# 美团订单可见商品组合前后比较", "",
        "期间：8月14—20日与8月25—31日；单位元；按账单日期，与上一步应收口径一致。",
        "可见商品组合=标准商品名和购买数量，不包括报表缺失的选菜详情。同组不保证菜品选择完全相同，更不能直接解释为同款涨价。", "",
        "## 覆盖核验", *markdown_table(pd.DataFrame(audits)), "",
        "## 每单应收变化分解", *markdown_table(summary), "",
        "共同组合采用对称分解（前后权重均值），是统计恒等式而非因果归因。单期出现组合单列，不虚构另一时期价格。", "",
        "## 两期共同组合", *markdown_table(shared), "",
        "## 全部组合", *markdown_table(comparison), "",
        "## 解释边界",
        "- 组内变化仍包含套餐选菜、加价选项、优惠、平台扣费及下单时段变化，不是纯售价效果。",
        "- 每个完整订单只进入一个组，不把订单收入分摊给商品；套餐一份按一个销售单位计。",
        "- 单期组合贡献与共同组结构贡献应合看，不能只看前者便称为结构改善。",
        "- 缺少成本明细的账单保留在独立组，仍计入150/90单分母和应收；不是给未出餐订单补成本。",
        "- 小样本组合不宜据此调整售价；余额还要考虑食材包装、独立推广费用与共同期间费用。", "",
        "## 逐单归组", *markdown_table(orders[["订单编号", "账单日期", "阶段", "组合说明", "商家应收款"]])]
    path = Path(__file__).resolve().parent / "学习输出" / "美团订单组合前后比较.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(pd.DataFrame(audits).to_string(index=False))
    print(summary.to_string(index=False))
    print(shared.to_string(index=False))
    print(path)
    return comparison, summary


if __name__ == "__main__":
    main()
