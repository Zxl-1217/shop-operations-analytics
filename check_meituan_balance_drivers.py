"""每单余额前后变化的账面分解，非因果归因。"""

from decimal import Decimal
from pathlib import Path

import pandas as pd

from check_meituan_balance import main as load_daily, money, markdown_table
from check_meituan_promotion_change import summarize_period, PERIODS
from check_meituan_settlement import main as load_ledger


def decompose(daily, transactions, start, end):
    """返回(分项表,期间汇总)，仅处理美团33128323已核验数据。

    daily: 每天一行的DataFrame，使用summarize_period说明的全部12字段：
      日期、有效订单、纳入成本订单数、缺选菜套餐条目数、充值还原后收入、
      点金推广计入费用、成本下限、成本上限、余额下限、余额上限、
      是否推广估算、核对状态；另须报表原始收入、主账户充值加回金额。
      日期为Timestamp，金额为Decimal或数值。额外字段忽略。
    transactions: 每笔账单交易一行的DataFrame，全部所需字段为：
      账单日期(Timestamp)、交易类型(str)、商家应收款(带正负号的Decimal)。
      同一订单允许多行，不按订单号去重。额外字段忽略。
    start/end: 包含首尾的YYYY-MM-DD字符串。
    分项表全部字段：项目、期间影响下限、期间影响上限、每单影响下限、
      每单影响上限。收入为正、费用为负，成本影响区间取负的成本上限/下限。
    期间汇总dict字段见summarize_period。每单分母为日报有效订单，
    不把日级费用分配到真实订单；零订单拒绝进行每单分解。
    """
    summary = summarize_period(daily, start, end)
    count = Decimal(summary["有效订单"])
    if not count:
        raise ValueError("零订单期间不能计算每单分解")
    days = daily.loc[daily["日期"].between(start, end)]
    ledger = transactions.loc[transactions["账单日期"].between(start, end)].copy()
    if ledger["交易类型"].isna().any():
        raise ValueError("交易类型缺失")
    ledger["商家应收款"] = ledger["商家应收款"].map(money)
    if ledger["商家应收款"].isna().any():
        raise ValueError("账单金额缺失")
    tolerance = Decimal("0.000001")
    for _, row in days.iterrows():
        net = sum(ledger.loc[ledger["账单日期"].eq(row["日期"]), "商家应收款"], Decimal(0))
        original, recharge = money(row["报表原始收入"]), money(row["主账户充值加回金额"])
        if original is None or recharge is None or abs(net-original) > tolerance:
            raise ValueError("每日账单与原始收入不一致")
        if abs(original+recharge-money(row["充值还原后收入"])) > tolerance:
            raise ValueError("充值加回未对平")
    rows = []

    def add(label, lo, hi):
        rows.append({"项目": label, "期间影响下限": lo, "期间影响上限": hi,
                     "每单影响下限": lo/count, "每单影响上限": hi/count})

    for kind, group in ledger.groupby("交易类型", sort=True):
        amount = sum(group["商家应收款"], Decimal(0))
        add("账单："+kind, amount, amount)
    recharge = sum((money(v) for v in days["主账户充值加回金额"]), Decimal(0))
    add("主账户充值加回", recharge, recharge)
    add("点金推广消耗", -summary["点金推广计入费用"], -summary["点金推广计入费用"])
    add("食材包装成本", -summary["成本上限"], -summary["成本下限"])
    result = pd.DataFrame(rows)
    for bound in ["下限", "上限"]:
        if abs(sum(result["期间影响"+bound])-summary["余额"+bound]) > tolerance:
            raise ValueError("分项与余额未对平")
    return result, summary


def main():
    """无参数，读取核验流水和日表；写Markdown并返回变化分项DataFrame。"""
    daily, _ = load_daily(False)
    transactions, _, _ = load_ledger(False)
    parts, summaries = [], []
    for label, start, end in [PERIODS[0], PERIODS[2]]:
        part, summary = decompose(daily, transactions, start, end)
        parts.append(part.set_index("项目"))
        summaries.append({"阶段": label, **summary})
    before, after = parts
    labels = sorted(set(before.index) | set(after.index))
    before, after = [p.reindex(labels, fill_value=Decimal(0)) for p in parts]
    changes = pd.DataFrame({"项目": labels,
        "之前每单下限": before["每单影响下限"].tolist(),
        "之前每单上限": before["每单影响上限"].tolist(),
        "之后每单下限": after["每单影响下限"].tolist(),
        "之后每单上限": after["每单影响上限"].tolist(),
        "变化贡献下限": (after["每单影响下限"]-before["每单影响上限"]).tolist(),
        "变化贡献上限": (after["每单影响上限"]-before["每单影响下限"]).tolist()})
    for bound, opposite in [("下限", "上限"), ("上限", "下限")]:
        expected = summaries[1]["每单余额"+bound]-summaries[0]["每单余额"+opposite]
        if abs(sum(changes["变化贡献"+bound])-expected) > Decimal("0.000001"):
            raise ValueError("变化分解未对平")
    lines = ["# 美团每单余额改善分解", "",
        "关闭前8月14—20日，关闭后8月25—31日；8月21—24日为过渡期，不纳入此对照。单位：元。",
        "分母为期间日报有效订单数，之前150单、之后90单（实时数量见汇总）。这不是对每笔订单分摊费用。",
        "## 每单变化贡献", *markdown_table(changes), "",
        "正值表示提高余额，负值表示降低余额；食材包装保留上下限，不取中点。",
        "账单外卖订单金额已经扣除商家活动补贴、佣金及配送费等，不是顾客实付或商品售价。",
        "主账户充值流水与充值加回要合看，抵消部分只是资金转移，不是经营改善。",
        "## 期间汇总", *markdown_table(pd.DataFrame(summaries)), "",
        "## 账面总额分项（关闭前）", *markdown_table(parts[0].reset_index()), "",
        "## 账面总额分项（关闭后）", *markdown_table(parts[1].reset_index()), "",
        "## 限制与核验",
        "逐日账单净额与日报原始收入核对，分项和与每单余额变化上下限核对，均通过。",
        "赏金联盟及代运营沿用账单扣款日期，只拆开展示，不重复扣费，也不反推服务日期。",
        "同期存在售价和平台补贴调整、商品结构变化、单量变化及代运营。此为账面恒等式分解，不是推广关闭的因果效应。",
        "余额未扣共同期间费用或店主劳动成本；常规6%推广仍开启，不能从某一期间零扣款推断已经关闭。"]
    path = Path(__file__).resolve().parent / "学习输出" / "美团每单余额改善分解.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(changes.to_string(index=False))
    print(path)
    return changes


if __name__ == "__main__":
    main()
