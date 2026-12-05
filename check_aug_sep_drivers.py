"""8至9月三平台经营变化的账面分解，不作因果推断或定价建议。"""
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import pandas as pd

from check_same_store_balance import read_taobao, normalize_months, summarize_same_store, calculation_signature
from check_same_store_expenses import normalize_expenses, deduct_recorded_expenses
from check_meituan_balance import main as load_meituan, markdown_table
from check_jd_balance import main as load_jd
from check_meituan_settlement import normalize_transactions
from shop_analytics.store import load_store_daily
from shop_analytics.jd import decimal_amount

ROOT = Path(__file__).resolve().parent
MONTHS = ["2026-08", "2026-09"]


def bridge(before, after):
    """before、after各为一个平台的单月dict或Series，必需全部字段：
    订单数（纳入成本的真实订单正整数）、费用前贡献下限、费用前贡献上限、
    推广费、代运营费、自刷直接费用、余额下限、余额上限；金额均为元。
    费用前贡献指加回上述三项的分析值，已扣食材包装和其他平台扣费，非毛收入。
    返回4行情景DataFrame：前端点、后端点、订单量变化、每单变化、推广变化、
    代运营变化、自刷费用变化、余额变化。前两项使用前期每单贡献作基准。
    只能同一行情景相加，不能拼接各列端点；不是因果解释或新增订单利润预测。
    """
    counts = [decimal_amount(r["订单数"]) for r in [before, after]]
    if any(n is None or n <= 0 or n != n.to_integral_value() for n in counts):
        raise ValueError("分解需要正整数订单数")
    n0, n1 = counts
    for r in [before, after]:
        values = {k: decimal_amount(r[k]) for k in ["费用前贡献下限", "费用前贡献上限", "推广费", "代运营费", "自刷直接费用", "余额下限", "余额上限"]}
        if any(v is None for v in values.values()) or values["费用前贡献下限"] > values["费用前贡献上限"]:
            raise ValueError("贡献或费用数据无效")
        for side in ["下限", "上限"]:
            if abs(values["费用前贡献"+side]-sum(values[k] for k in ["推广费", "代运营费", "自刷直接费用"])-values["余额"+side]) > D("0.00001"):
                raise ValueError("费用前后未对平")
    rows = []
    for a, b in product(["下限", "上限"], repeat=2):
        core0, core1 = decimal_amount(before["费用前贡献"+a]), decimal_amount(after["费用前贡献"+b])
        row = {"前端点": a, "后端点": b, "订单量变化": (n1-n0)*core0/n0,
               "每单变化": n1*(core1/n1-core0/n0)}
        for field, label in [("推广费", "推广变化"), ("代运营费", "代运营变化"), ("自刷直接费用", "自刷费用变化")]:
            row[label] = decimal_amount(before[field])-decimal_amount(after[field])
        row["余额变化"] = decimal_amount(after["余额"+b])-decimal_amount(before["余额"+a])
        if abs(sum(row[k] for k in ["订单量变化", "每单变化", "推广变化", "代运营变化", "自刷费用变化"])-row["余额变化"]) > D("0.00001"):
            raise ValueError("变化分解未对平")
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    """无参数。实时重算美团京东，读取有效淘宝快照，返回(月指标表,分解表)。
    月指标每平台每月一行：平台、月份、日历天数、订单数、日历日均订单、
    推广费、代运营费、自刷直接费用、余额下限/上限、费用前贡献下限/上限、
    费用前每单下限/上限、每单推广费。所有金额Decimal，不取套餐区间中点。
    本次只写独立分析报告，不修改价格、原始数据或正式费用算法。
    """
    signature = calculation_signature()
    taobao = read_taobao()
    td = load_store_daily(sorted((ROOT/"源数据报表").glob("2026-*/门店报表/*按天.xlsx")))
    _, mt = load_meituan(False)
    _, _, jd = load_jd(False)
    frames = []
    for month in MONTHS:
        for path in sorted((ROOT/f"源数据报表/{month}/门店订单明细").glob("*.xlsx")):
            if path.name.startswith("~$"):
                continue
            frame = pd.read_excel(path, sheet_name="订单明细", dtype=str)
            frame["来源文件"], frame["来源行"] = str(path), range(2, len(frame)+2)
            frames.append(frame)
    ledger = normalize_transactions(pd.concat(frames, ignore_index=True))
    ledger["月份"] = ledger["账单日期"].dt.strftime("%Y-%m")
    agency = -ledger.loc[ledger["交易类型"].eq("代运营服务")].groupby("月份")["商家应收款"].sum()
    platforms = normalize_months(taobao, mt, jd)
    combined = summarize_same_store(platforms)
    expenses = normalize_expenses(pd.read_excel(ROOT/"补充资料.xlsx", sheet_name="期间费用", header=3, dtype={"门店编码": "string"}))
    final = deduct_recorded_expenses(combined, expenses)
    rows = []
    for month in MONTHS:
        for name, source in [("淘宝闪购", taobao), ("美团外卖", mt), ("京东外卖", jd)]:
            p = platforms.loc[platforms["平台"].eq(name) & platforms["月份"].eq(month)]
            if len(p) != 1 or not bool(p.iloc[0]["可汇总"]):
                raise ValueError(f"{name}{month}未完整通过")
            row = source.loc[source["月份"].eq(month)].iloc[0]
            if name == "淘宝闪购":
                n = int(td.loc[td["日期"].dt.strftime("%Y-%m").eq(month), "有效订单"].sum())
                promo = decimal_amount(row["月度扣食材包装后余额"])-decimal_amount(row["月度扣推广后余额"])
                agent, self_fee = D(0), D(0)
            elif name == "美团外卖":
                n = int(row["纳入成本订单数"])
                promo, agent, self_fee = decimal_amount(row["点金推广计入费用"]), agency.get(month, D(0)), decimal_amount(row["自刷直接费用"])
            else:
                n = int(row["纳入成本订单数"])
                promo, agent, self_fee = decimal_amount(row["门店推广费用"]), D(0), D(0)
            lo, hi = (decimal_amount(p.iloc[0]["余额"+side]) for side in ["下限", "上限"])
            added = promo+agent+self_fee
            rows.append({"平台": name, "月份": month, "日历天数": pd.Period(month).days_in_month,
                         "订单数": n, "日历日均订单": D(n)/D(pd.Period(month).days_in_month),
                         "推广费": promo, "代运营费": agent, "自刷直接费用": self_fee,
                         "余额下限": lo, "余额上限": hi,
                         "费用前贡献下限": lo+added, "费用前贡献上限": hi+added,
                         "费用前每单下限": (lo+added)/D(n), "费用前每单上限": (hi+added)/D(n),
                         "每单推广费": promo/D(n)})
    summary = pd.DataFrame(rows)
    changes, parts = [], []
    for name, group in summary.groupby("平台"):
        a, b = group.sort_values("月份").iloc[0], group.sort_values("月份").iloc[1]
        table = bridge(a, b)
        table.insert(0, "平台", name)
        parts.append(table)
        changes.append({"平台": name, "订单数变化": int(b["订单数"]-a["订单数"]),
                        "订单变化率": f"{b['订单数']/a['订单数']-1:.2%}",
                        "余额变化下限": b["余额下限"]-a["余额上限"],
                        "余额变化上限": b["余额上限"]-a["余额下限"],
                        "推广费变化": b["推广费"]-a["推广费"],
                        "代运营费变化": b["代运营费"]-a["代运营费"]})
    decomposed = pd.concat(parts, ignore_index=True)
    total = final.loc[final["月份"].isin(MONTHS)]
    if not total["结果检查"].eq("可计算（仅扣已记录费用）").all() or len(total) != 2:
        raise ValueError("共同费用核对未通过")
    a, b = total.sort_values("月份").iloc[0], total.sort_values("月份").iloc[1]
    change_lo = b["扣已记录费用后余额下限"]-a["扣已记录费用后余额上限"]
    change_hi = b["扣已记录费用后余额上限"]-a["扣已记录费用后余额下限"]
    types = ledger.groupby(["月份", "交易类型"], as_index=False)["商家应收款"].sum()
    lines = ["# 8月至9月亏损变化拆解", "",
        f"整店扣已记录费用后余额变化区间：{change_lo:.4f}至{change_hi:.4f}元。负数代表变差。", "",
        "## 各平台变化", *markdown_table(pd.DataFrame(changes)), "",
        "## 每月指标", *markdown_table(summary), "",
        "订单数采用纳入成本的真实订单：剔除取消、确认未出餐及自刷；淘宝已完结且成本通过。美团8月550笔，不是保留一笔未出餐订单的551笔平台调整数。", "",
        "费用前贡献仅加回单独分析的补充资料推广、账单代运营和已确认自刷直接费用；已经扣食材包装及佣金配送、赏金等其他费用。此值是月度分析口径，含月内其他收支，不等于每笔订单边际利润。", "",
        "## 数量、每单与费用分解", *markdown_table(decomposed), "",
        "以前期每单费用前贡献为基准：数量项=(9月单量-8月单量)*8月每单；每单项=9月单量*(9月每单-8月每单)。加上各项费用节省，精确等于余额变化。这是记账分解，不证明因果。每行是一组前后成本端点情景，只可同行相加。", "",
        "## 共同费用及最终结果", *markdown_table(total[["月份", "店面租金", "员工工资", "水电费", "已记录期间费用合计", "扣已记录费用后余额下限", "扣已记录费用后余额上限"]]), "",
        "## 美团实际账单费用追溯", *markdown_table(types), "",
        "## 解释限制",
        "- 8月31天、9月30天，表中日均是日历日均，不冒充营业日均。9月25、26日确认歇业；不能把月度下降全归于活动退出或涨价。",
        "- 美团9月仍含退出活动前和代运营扣款阶段，不代表当前持续经营状态；9月27日调价后仅数天，不能从月表判断价格因果。",
        "- 补充资料推广费用不是全部推广支出；美团赏金、津贴、站外等已在账单应收内扣除，不重复扣。推广每单费用是全店分摊比值，不能称广告获客成本或ROI。",
        "- 代运营按账单扣款日期；加回自刷直接费用45.51元只作变化分析，正式8月亏损仍保留。不推算自刷间接影响。",
        "- 套餐缺选菜区间不取中点，前后月份端点独立组成保守变化范围，不是统计置信区间。",
        "- 固定费用按更正后两月各8166.70元，水电更正改变历史数值，但不构成本次8月至9月的新增支出。店主劳动成本未计。"]
    if signature != calculation_signature():
        raise ValueError("运行期间输入发生变化")
    path = ROOT/"学习输出/8月至9月亏损变化拆解.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print("\n".join(markdown_table(pd.DataFrame(changes))))
    print("\n".join(markdown_table(summary)))
    print("\n".join(markdown_table(decomposed)))
    print("整店余额变化", change_lo, change_hi)
    print(path)
    return summary, decomposed


if __name__ == "__main__":
    main()
