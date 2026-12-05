"""用户确认自刷订单的独立核对与真实订单应收修正；不覆盖平台原账。"""

from decimal import Decimal as D
from pathlib import Path

import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_basket_change import compare_groups
from check_meituan_item_rules import main as read_items
from check_meituan_order_categories import classify_orders
from check_meituan_settlement import main as load_ledger


from shop_analytics.meituan_exclusions import CONFIRMED_SELF_ORDERS as SELF_ORDERS


def exclude_self_orders(frame):
    """frame是订单或商品DataFrame；唯一必需字段订单编号(str)，其他列原样保留。
    返回剔除用户确认三笔自刷订单后的副本，不修改原表、不按退款状态推断。
    此函数仅用于真实订单表现分析，不能用于直接删除现金账单费用。
    """
    if frame["订单编号"].isna().any():
        raise ValueError("订单编号缺失")
    return frame.loc[~frame["订单编号"].isin(SELF_ORDERS)].copy()


def main():
    """无参数。输出三笔原账、修正应收对照和组合表；不推断食材或刷单净损失。"""
    ledger, _, _ = load_ledger(False)
    items, _ = read_items(False)
    primary = ledger.loc[ledger["交易类型"].eq("外卖订单")].copy()
    found = primary.loc[primary["订单编号"].isin(SELF_ORDERS)]
    if len(found) != 3 or set(found["订单编号"]) != SELF_ORDERS:
        raise ValueError("三笔自刷主记录未完整匹配")
    linked = ledger.loc[ledger["订单编号"].isin(SELF_ORDERS)].copy()
    labels = classify_orders(items)
    detail = found[["订单编号", "账单日期", "商家应收款"]].merge(labels, on="订单编号", how="left", validate="one_to_one")
    records, selected = [], []
    windows = [("8月整月", "2026-08-01", "2026-08-31"),
               ("关闭前", "2026-08-14", "2026-08-20"),
               ("过渡期", "2026-08-21", "2026-08-24"),
               ("关闭后", "2026-08-25", "2026-08-31")]
    for stage, start, end in windows:
        original = primary.loc[primary["账单日期"].between(start, end)]
        clean = exclude_self_orders(original)
        records.append({"期间": stage, "原账单订单数": len(original), "剔除自刷单数": len(original)-len(clean),
                        "修正账单订单数": len(clean), "原订单应收": sum(original["商家应收款"], D(0)),
                        "修正订单应收": sum(clean["商家应收款"], D(0)),
                        "修正每单应收": sum(clean["商家应收款"], D(0))/D(len(clean)) if len(clean) else None})
        if stage in ["关闭前", "关闭后"]:
            group = clean[["订单编号", "商家应收款"]].merge(labels[["订单编号", "订单大类"]], on="订单编号", how="left", validate="one_to_one")
            group["组合说明"] = group["订单大类"].fillna("未纳入商品成本明细")
            group["阶段"] = stage
            selected.append(group)
    comparison, contributions = compare_groups(pd.concat(selected, ignore_index=True))
    summary = pd.DataFrame(records)
    lines = ["# 美团自刷订单剔除核对", "",
        "用户确认三笔为自刷，真实销量、商品结构和订单应收分析全部排除；原始账单不修改。此前含这三笔的8月及前后比较报告不再作为真实经营结论。",
        "这里只修正外卖订单应收，不是整店余额或现金损失。佣金、配送费、推广等实际费用不能随刷单记录一起抹去；是否实际出餐耗材待用户确认。", "",
        "## 三笔明细", *markdown_table(detail[["订单编号", "账单日期", "组合说明", "可识别主食份数", "商家应收款"]]), "",
        "## 修正订单应收", *markdown_table(summary), "",
        "这里的单数是外卖订单主账单行数，不篡改平台日报有效订单原始值。原先确认的退款未出餐记录仍按原规则单独保留，不能把本表叫作纯出餐单数。", "",
        "## 修正大类对照", *markdown_table(comparison), "",
        "## 修正变化分解", *markdown_table(contributions), "",
        "## 自刷关联账单（保留现金痕迹）",
        *markdown_table(linked[["订单编号", "账单日期", "交易类型", "交易描述", "商家应收款", "佣金(实付)", "配送服务费(含补贴)"]]), "",
        "外卖订单行里的佣金配送费已包含在该行应收，不重复扣除；独立附加交易另列。上表不是实际自刷净支出，还缺付款来源、返还、实际耗材等确认。",
        "本次不刷新网页或正式月度余额，避免在成本未确认时发布新的利润结论。"]
    path = Path(__file__).resolve().parent / "学习输出" / "美团自刷订单剔除核对.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(detail[["订单编号", "账单日期", "可识别主食份数", "商家应收款"]].to_string(index=False))
    print(summary.to_string(index=False))
    print(contributions.to_string(index=False))
    print(path)
    return summary, comparison


if __name__ == "__main__":
    main()
