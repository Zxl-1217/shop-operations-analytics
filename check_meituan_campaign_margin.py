"""按单条单份、活动标记及补贴原文筛选，核对四款活动商品历史贡献。"""
from decimal import Decimal as D
from pathlib import Path
import pandas as pd
from check_meituan_settlement import main as load_ledger
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import summarize_orders
from check_meituan_campaign import TARGETS, FLAGS, find_activity
from check_meituan_balance import markdown_table
from shop_analytics.meituan_exclusions import exclusion_reasons
from shop_analytics.jd import decimal_amount


def main():
    """无传入参数。只读历史订单、账单和已确认成本规则，输出逐单与分组表。

    样本限2026-07-21至08-31已完成、非排除、单条单份目标商品订单，
    必须有活动标记、唯一同名活动原文及正平台补贴，不推断混合购物篮收入。
    逐单表字段：订单编号、日期、商品、平台补贴、活动原文、成本下限、成本上限、
    关联净应收、贡献下限、贡献上限、赏金扣费、赏金分组。
    金额单位元；贡献下限用成本上限，贡献上限用成本下限，不使用区间中点。
    分组表字段：商品、赏金分组、订单数、平均贡献下限、平均贡献上限、
    明确负贡献、跨零、最低贡献下限。两种分组是实际不同订单，不是因果对照。
    返回(逐单DataFrame,分组DataFrame)，输出Markdown，不修改原始表。
    """
    ledger, _, _ = load_ledger(False)
    items, raw = read_items(False)
    costs = summarize_orders(items, raw[["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]]).set_index("订单编号")
    raw = raw.loc[raw["订单状态"].eq("已完成") & exclusion_reasons(raw).eq("")].copy()
    raw["下单时间"] = pd.to_datetime(raw["下单时间"], errors="raise")
    raw = raw.loc[raw["下单时间"].between("2026-07-21", "2026-09-01", inclusive="left")].set_index("订单编号")
    net = ledger.groupby("订单编号")["商家应收款"].sum()
    primary_ids = set(ledger.loc[ledger["交易类型"].eq("外卖订单"), "订单编号"])
    bounty = ledger.loc[ledger["交易类型"].eq("赏金联盟服务费")].groupby("订单编号")["商家应收款"].sum()
    rows = []
    for key, part in items.loc[items["订单编号"].isin(raw.index)].groupby("订单编号"):
        if len(part) != 1 or decimal_amount(part.iloc[0]["数量"]) != D(1):
            continue
        name = part.iloc[0]["商品名称"]
        if name not in TARGETS or not raw.loc[key, FLAGS].eq("是").any():
            continue
        matches = find_activity(raw.loc[key, "活动信息"], name)
        if len(matches) != 1 or not matches[0]["平台承担"] or matches[0]["平台承担"] <= 0:
            continue
        if key not in primary_ids or key not in costs.index:
            raise ValueError(f"样本缺账单或成本：{key}")
        lo, hi = (decimal_amount(costs.loc[key, c]) for c in ["订单成本下限", "订单成本上限"])
        if lo is None or hi is None or lo < 0 or hi < lo:
            raise ValueError(f"成本区间无效：{key}")
        fee = bounty.get(key, D(0))
        rows.append({"订单编号": key, "日期": raw.loc[key, "下单时间"].strftime("%Y-%m-%d"),
                     "商品": TARGETS[name][0], "平台补贴": matches[0]["平台承担"], "活动原文": matches[0]["原文"],
                     "成本下限": lo, "成本上限": hi, "关联净应收": net[key],
                     "贡献下限": net[key]-hi, "贡献上限": net[key]-lo, "赏金扣费": fee,
                     "赏金分组": "有赏金扣费" if fee < 0 else "无赏金扣费"})
    detail = pd.DataFrame(rows)
    if detail.empty:
        raise ValueError("无符合条件样本")
    groups = []
    for (name, label), part in detail.groupby(["商品", "赏金分组"]):
        groups.append({"商品": name, "赏金分组": label, "订单数": len(part),
                       "平均贡献下限": sum(part["贡献下限"])/D(len(part)),
                       "平均贡献上限": sum(part["贡献上限"])/D(len(part)),
                       "明确负贡献": int(part["贡献上限"].lt(0).sum()),
                       "跨零": int((part["贡献下限"].lt(0) & part["贡献上限"].ge(0)).sum()),
                       "最低贡献下限": min(part["贡献下限"])})
    summary = pd.DataFrame(groups)
    lines = ["# 四款神抢手商品有补贴历史贡献", "",
             "范围：7月21日至8月31日，单条单份、有活动标记且同名活动原文明示平台补贴的真实订单。非全量商品销量，未分摊混合购物篮；小样本不可外推。", "",
             "贡献=截至8月31日同订单账单净额-食材包装标准成本。佣金、配送费及已关联保险、推广扣费退款均已计入；平台补贴不再次加收入。未扣点金、代运营、无订单号费用和共同期间费用，不是净利润。", "",
             "套餐选择缺失保留成本上下限；分组平均上下限不是统计置信区间。有无赏金是不同订单，不代表赏金的因果影响，亦未把历史费用加回。", "",
             *markdown_table(summary), "", "## 逐单证据", *markdown_table(detail)]
    path = Path(__file__).resolve().parent / "学习输出/四款神抢手商品有补贴历史贡献.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print("\n".join(markdown_table(summary)))
    print(path)
    return detail, summary


if __name__ == "__main__":
    main()
