"""外卖订单应收变化的账单字段分解，不重复增加平台补贴。"""

from decimal import Decimal
from pathlib import Path

import pandas as pd

from check_meituan_balance import main as load_daily, markdown_table
from check_meituan_promotion_change import PERIODS, summarize_period
from check_meituan_settlement import main as load_ledger
from shop_analytics.jd import decimal_amount


COMPONENTS = ["商品总价", "打包费", "商家对顾客的活动补贴", "佣金(实付)",
              "配送服务费(含补贴)", "公益捐款", "用户支付配送费"]


def summarize_receivable(transactions, start, end, order_count):
    """按账单日期汇总，返回(分项DataFrame, 核验dict)。

    transactions: 已核验美团33128323账单DataFrame，每笔交易一行。
      全部所需字段：账单日期(Timestamp)、交易类型(str)、订单编号(str)、
      商家应收款、商品总价、打包费、商家对顾客的活动补贴、佣金(实付)、
      配送服务费(含补贴)、公益捐款、用户支付配送费。
      金额允许Decimal或数值文本，保留正负号；仅打包费的'-'代表0。
      可有其他字段但不使用。不含平台补贴二次加回。
    start/end: 包含首尾日期的YYYY-MM-DD字符串。
    order_count: 同期日报有效订单总数，正整数；不是流水行数。
    返回分项字段：项目、期间金额、每单金额。
    核验dict全部字段：日报有效订单、账单外卖订单数、账单应收合计、
      分项合计、分项差额、每单账单应收。
    只选择外卖订单交易，独立的联盟、保险等费用留在上一步报告。
    """
    count = decimal_amount(order_count)
    if count is None or count <= 0 or count != count.to_integral_value():
        raise ValueError("日报有效订单必须为正整数")
    if pd.Timestamp(end) < pd.Timestamp(start):
        raise ValueError("日期范围反向")
    data = transactions.loc[transactions["交易类型"].eq("外卖订单") &
                            transactions["账单日期"].between(start, end)].copy()
    if data.empty or data["订单编号"].isna().any() or data["订单编号"].duplicated().any():
        raise ValueError("外卖订单为空或订单编号缺失重复")
    for col in COMPONENTS + ["商家应收款"]:
        data[col] = data[col].map(lambda v: decimal_amount(0 if col == "打包费" and isinstance(v, str) and v == "-" else v))
        if data[col].isna().any():
            raise ValueError(f"{col}金额缺失或无效")
    for _, row in data.iterrows():
        if abs(sum(row[col] for col in COMPONENTS)-row["商家应收款"]) > Decimal("0.000001"):
            raise ValueError("逐笔应收分项未对平")
    totals = {col: sum(data[col], Decimal(0)) for col in COMPONENTS}
    net = sum(data["商家应收款"], Decimal(0))
    result = pd.DataFrame([{"项目": col, "期间金额": amount, "每单金额": amount/count}
                           for col, amount in totals.items()])
    audit = {"日报有效订单": int(count), "账单外卖订单数": len(data),
             "账单应收合计": net, "分项合计": sum(totals.values()),
             "分项差额": sum(totals.values())-net, "每单账单应收": net/count}
    return result, audit


def main():
    """无参数，读取日表和账单；写独立报告，返回(对照分项表,核验表)。"""
    daily, _ = load_daily(False)
    ledger, _, _ = load_ledger(False)
    parts, audits = [], []
    for label, start, end in [PERIODS[0], PERIODS[2]]:
        period = summarize_period(daily, start, end)
        part, audit = summarize_receivable(ledger, start, end, period["有效订单"])
        parts.append(part.set_index("项目"))
        audits.append({"阶段": label, "开始日期": start, "结束日期": end, **audit})
    before, after = parts
    comparison = pd.DataFrame({"之前期间金额": before["期间金额"],
        "之后期间金额": after["期间金额"], "之前每单": before["每单金额"],
        "之后每单": after["每单金额"], "每单变化贡献": after["每单金额"]-before["每单金额"]}).reset_index()
    change = audits[1]["每单账单应收"]-audits[0]["每单账单应收"]
    if abs(sum(comparison["每单变化贡献"])-change) > Decimal("0.000001"):
        raise ValueError("应收变化贡献未对平")
    audit_table = pd.DataFrame(audits)
    lines = ["# 美团每单外卖订单应收变化分解", "",
        "比较8月14—20日与8月25—31日，8月21—24日单列过渡期、不参与比较。单位元。",
        "全部使用账单日期和同期日报有效订单分母，与每单余额分解一致。不是商品售价或逐笔订单成本分摊。", "",
        "## 字段对照", *markdown_table(comparison), "",
        f"每单应收合计变化：{change:.4f}元。", "",
        "商品总价与商家活动补贴的合计变化："
        f"{sum(comparison.loc[comparison['项目'].isin(['商品总价', '商家对顾客的活动补贴']), '每单变化贡献']):.4f}元/单。", "",
        "## 核验", *markdown_table(audit_table), "",
        "逐笔金额恒等式和变化贡献合计均通过；商品总价+打包费+商家活动补贴+佣金+配送服务费+公益捐款+用户支付配送费=外卖订单商家应收款。全部保留原始正负号。", "",
        "## 如何解释",
        "- 商品总价是原价口径：每单金额上升可能来自更贵的组合、多份商品、加价选项或定价变化，不能直接当成涨价收益。",
        "- 商家活动补贴为负值，变化为正才表示每单优惠支出减少；仍不能直接推出同商品优惠力度变化。",
        "- 佣金和配送费是扣款金额，不是费率。本表不能证明平台调高或调低费率。",
        "- 美团活动补贴不再次加回；赏金联盟等独立交易已在上一层分解，不再混入此表。",
        "- 同期有神抢手补贴和售价调整、商品结构变化、单量变化，本表不能识别单一因素的因果效果。",
        "- 下一层需按同类商品组合比较订单应收，套餐缺选菜无法还原的部分继续保留不确定性。"]
    path = Path(__file__).resolve().parent / "学习输出" / "美团每单订单应收变化分解.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(comparison.to_string(index=False))
    print(audit_table.to_string(index=False))
    print(path)
    return comparison, audit_table


if __name__ == "__main__":
    main()
