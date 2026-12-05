"""按下单时刻核验减配送费活动文本，不覆盖账单金额。"""

from decimal import Decimal as D
from pathlib import Path
import re
import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_item_rules import main as read_items
from check_meituan_campaign import TARGETS
from shop_analytics.jd import decimal_amount
from shop_analytics.meituan_exclusions import exclusion_reasons

ROOT = Path(__file__).resolve().parent
RAISE = pd.Timestamp("2026-08-18 16:39:20")
RESTORE = pd.Timestamp("2026-08-25 14:55:28")


def parse_discount(text):
    """text为订单活动信息字符串；返回(标注优惠Decimal或None,商家承担Decimal或None,
    原文str,提取状态str)。找不到、重复匹配或格式不完整不补零。
    商家承担只取该减配送费片段，不使用其他活动的商家承担。
    """
    if not isinstance(text, str) or "减配送费" not in text:
        return None, None, "", "未见减配送费记录"
    matches = list(re.finditer(r"减配送费(\d+(?:\.\d+)?)元\[([^\]]*)\]", text))
    if len(matches) != 1 or text.count("减配送费") != 1:
        return None, None, text, "格式或重复记录待核验"
    match = matches[0]
    merchant = re.search(r"商家承担:\s*(\d+(?:\.\d+)?)元", match[2])
    return D(match[1]), D(merchant[1]) if merchant else None, match[0], "已提取" if merchant else "商家承担缺失"


def audit_orders(raw):
    """raw为每单一行的美团订单DataFrame，全部必需字段：订单编号、订单状态、
    下单时间、活动信息、订单实付。状态和活动为字符串，时间可解析，实付可转Decimal。
    先排除取消、自刷及确认未出餐退款，再按下单时间筛8月（不使用结算日）。
    返回保留原字段并新增：阶段、预期优惠、标注优惠、减配送商家承担、减配送原文、
    提取状态、规则检查。三时段分别为3/3.5/3元，精确时刻含于新阶段。
    无活动记录为无法核验而非不匹配，不认定每笔订单应当享受此活动。
    """
    data = raw.loc[raw["订单状态"].eq("已完成") & exclusion_reasons(raw).eq("")].copy()
    data["下单时间"] = pd.to_datetime(data["下单时间"], errors="raise")
    if data["下单时间"].isna().any() or data["订单编号"].duplicated().any():
        raise ValueError("时间缺失或订单重复")
    data = data.loc[data["下单时间"].between("2026-08-01", "2026-09-01", inclusive="left")].sort_values("下单时间")
    data["订单实付"] = data["订单实付"].map(decimal_amount)
    if data["订单实付"].isna().any():
        raise ValueError("订单实付缺失")
    data["阶段"] = data["下单时间"].map(lambda t: "恢复前3元" if t < RAISE else "提高到3.5元" if t < RESTORE else "恢复3元")
    data["预期优惠"] = data["下单时间"].map(lambda t: D("3.5") if RAISE <= t < RESTORE else D(3))
    parsed = pd.DataFrame([parse_discount(t) for t in data["活动信息"]], index=data.index,
                          columns=["标注优惠", "减配送商家承担", "减配送原文", "提取状态"])
    data = pd.concat([data, parsed], axis=1)
    data["规则检查"] = data.apply(lambda r: "无法核验" if r["提取状态"] != "已提取" else
                                  "符合确认规则" if r["标注优惠"] == r["预期优惠"] else "与确认规则不符", axis=1)
    return data


def main():
    """无参数，生成逐单核验报告及同类商品整单实付对照，原始金额不改写。"""
    items, raw = read_items(False)
    fields = ["订单编号", "订单状态", "下单时间", "活动信息", "订单实付"]
    data = audit_orders(raw[fields])
    groups = {}
    for key, part in items.groupby("订单编号"):
        if len(part) == 1 and float(part.iloc[0]["数量"]) == 1 and part.iloc[0]["商品名称"] in TARGETS:
            groups[key] = TARGETS[part.iloc[0]["商品名称"]][0]
    data["单份目标商品组"] = data["订单编号"].map(groups).fillna("其他组合")
    rows = []
    for stage, group in data.groupby("阶段", sort=False):
        good = group.loc[group["提取状态"].eq("已提取")]
        rows.append({"阶段": stage, "真实出餐订单": len(group), "已提取订单": len(good),
                     "规则不符": int(group["规则检查"].eq("与确认规则不符").sum()),
                     "无法核验": int(group["规则检查"].eq("无法核验").sum()),
                     "已提取平均商家承担": sum(good["减配送商家承担"], D(0))/len(good) if len(good) else None})
    comparisons = []
    for label, start, end in [("8月14—20日", "2026-08-14", "2026-08-21"), ("8月26—31日", "2026-08-26", "2026-09-01")]:
        selected = data.loc[data["下单时间"].between(start, end, inclusive="left") & data["单份目标商品组"].ne("其他组合")]
        for group_name, group in selected.groupby("单份目标商品组"):
            known = group.loc[group["提取状态"].eq("已提取")]
            comparisons.append({"期间": label, "单份商品组": group_name, "订单数": len(group),
                                "平均订单实付": sum(group["订单实付"])/len(group),
                                "实付最低": group["订单实付"].min(), "实付最高": group["订单实付"].max(),
                                "可提取配送优惠订单数": len(known),
                                "平均减配送商家承担": sum(known["减配送商家承担"], D(0))/len(known) if len(known) else None})
    summary, comparison = pd.DataFrame(rows), pd.DataFrame(comparisons)
    columns = ["订单编号", "下单时间", "单份目标商品组", "订单实付", "预期优惠", "标注优惠", "减配送商家承担", "减配送原文", "提取状态", "规则检查"]
    boundary = pd.concat([pd.concat([data.loc[data["下单时间"].lt(t)].tail(2), data.loc[data["下单时间"].ge(t)].head(2)]) for t in [RAISE, RESTORE]]).drop_duplicates("订单编号")
    lines = ["# 美团减配送费时间点及顾客实付核对", "",
        "精确按下单时间：8月18日16:39:20起3元变3.5元，8月25日14:55:28起恢复3元。恢复时间以用户核实的后台修改时间为准，替代此前观察到的16:30:35订单时刻。排除自刷、取消、确认未出餐；不根据结算时间判断优惠阶段。", "",
        "## 三阶段活动核验", *markdown_table(summary), "",
        "## 时间边界前后订单", *markdown_table(boundary[columns]), "",
        "## 单条单份目标商品的整单实付", *markdown_table(comparison), "",
        "14—20日是原前期窗口且配送优惠混合；26—31日排除25日恢复优惠混合日。天数和星期不同，均值仅为描述。此表只限一条商品且购买一份的订单，不含其他加购条目，但仍可能有套餐内部加价选项、其他券和不同配送距离。",
        "实付是原订单报表字段，不一定等同商品展示价；不能用前后平均实付差直接测算商品涨价或配送优惠减少的独立效果。",
        "标注优惠是活动文本金额；商家承担是同片段原文明示值，不一定等于标注优惠，未推定差额原因。没有把它再扣一次到商家到账或成本。", "",
        "## 待核验订单", *markdown_table(data.loc[data["规则检查"].ne("符合确认规则"), columns]), "",
        "无减配送记录不视为优惠0元或违反规则；需要考虑订单是否适用该活动。不得用缺失字段反推顾客实际配送优惠。", "",
        "## 全量追溯", *markdown_table(data[columns])]
    path = ROOT/"学习输出/美团减配送费时间点及顾客实付核对.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(summary.to_string(index=False))
    print(comparison.to_string(index=False))
    print(boundary[columns].to_string(index=False))
    print(path)
    return data, summary, comparison


if __name__ == "__main__":
    main()
