"""点金推广曝光和进店效率，只读补充资料，不推断成交或增量回报。"""

from pathlib import Path

import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_promotion_change import PERIODS

ROOT = Path(__file__).resolve().parent
OWN = ["实际消耗金额", "推广曝光量", "推广进店量", "进店率（%）", "单次进店成本"]
PEER = ["推广花费（附近同行均值）", "推广曝光量（附近同行均值）", "推广进店量（附近同行均值）",
        "进店率（附近同行均值）（%）", "单次进店成本（附近同行均值）"]


def audit_traffic(raw):
    """raw为每日推广费用DataFrame，每日期/门店/项目一行。全部所需字段：
    日期、门店编码、推广工具或项目，以及OWN和PEER常量列出的10个数值字段。
    进店率（%）填百分数数值，例如4.23表示4.23%，不是0.0423。
    筛选33128323、点金推广、2026年8月，须31天完整且无重复。
    返回(日表,异常表)。日表保留输入字段，日期Timestamp，10数值列转数字，
    新增本店重算进店率百分数、本店重算进店成本；异常表字段为日期、对象、
    指标、原填值、重算值。同行是均值，比例不一致只作为复核提示，不判录入错误。
    """
    data = raw.loc[raw["门店编码"].astype(str).eq("33128323") & raw["推广工具或项目"].eq("点金推广")].copy()
    data["日期"] = pd.to_datetime(data["日期"], errors="raise").dt.normalize()
    data = data.loc[data["日期"].between("2026-08-01", "2026-08-31")].sort_values("日期")
    if list(data["日期"]) != list(pd.date_range("2026-08-01", "2026-08-31")):
        raise ValueError("8月日期缺失或重复，不能作为完整月分析")
    for col in OWN+PEER:
        data[col] = pd.to_numeric(data[col], errors="raise")
        if data[col].isna().any() or not data[col].ge(0).all() or data[col].isin([float('inf')]).any():
            raise ValueError(f"{col}缺失或无效")
    for col in OWN[1:3]:
        if not data[col].mod(1).eq(0).all():
            raise ValueError("本店次数必须为整数")
    data["本店重算进店率百分数"] = (data[OWN[2]]/data[OWN[1]].replace(0, float('nan')))*100
    data["本店重算进店成本"] = data[OWN[0]]/data[OWN[2]].replace(0, float('nan'))
    issues = []
    for _, row in data.iterrows():
        for name, cols in [("本店", OWN), ("附近同行均值", PEER)]:
            cost, exposure, visits, rate, unit = [row[c] for c in cols]
            # 页面可能截断或四舍五入到两位，允许末位一个单位的显示误差。
            for metric, shown, actual in [("进店率（%）", rate, visits/exposure*100 if exposure else None),
                                           ("单次进店成本", unit, cost/visits if visits else None)]:
                if actual is not None and abs(shown-actual) > 0.011:
                    issues.append({"日期": row["日期"], "对象": name, "指标": metric, "原填值": shown, "重算值": actual})
    return data, pd.DataFrame(issues, columns=["日期", "对象", "指标", "原填值", "重算值"])


def summarize_traffic(data, start, end):
    """data为audit_traffic日表，使用日期及OWN前三列；start/end为含首尾日期。
    返回dict全部字段：天数、花费元、曝光次数、进店次数、进店率百分数、
    单次进店成本元。比率均由期间总量计算，不平均每日比率；分母零返回None。
    """
    group = data.loc[data["日期"].between(start, end)].sort_values("日期")
    if group.empty or list(group["日期"]) != list(pd.date_range(start, end)):
        raise ValueError("期间日期不完整")
    spend, exposure, visits = [group[c].sum() for c in OWN[:3]]
    return {"天数": len(group), "花费元": round(float(spend), 2), "曝光次数": int(exposure),
            "进店次数": int(visits), "进店率百分数": float(visits/exposure*100) if exposure else None,
            "单次进店成本元": float(spend/visits) if visits else None}


def main():
    """无参数，只读补充资料，输出Markdown核对结果，不更新费用账本。"""
    raw = pd.read_excel(ROOT/"补充资料.xlsx", sheet_name="每日推广费用", header=3, dtype={"门店编码": str})
    data, issues = audit_traffic(raw)
    windows = [("8月整月", "2026-08-01", "2026-08-31"), *PERIODS]
    summary = pd.DataFrame([{"期间": stage, **summarize_traffic(data, start, end)} for stage, start, end in windows])
    peer = data[["日期", *PEER]].copy()
    lines = ["# 美团点金推广进店效率核对", "",
        "来源：补充资料.xlsx / 每日推广费用；门店33128323，点金推广，8月31天完整。实际消耗金额就是本店推广花费，不再增加另一笔费用。原工作簿未修改。", "",
        "## 本店期间比较", *markdown_table(summary.round(4)), "",
        "前期8月14—20日，过渡期21—24日，后期25—31日。截图显示推广曝光量、推广进店量单位为次，不能当作去重人数，也不直接与全店人数相减得出自然流量。", "",
        "## 原填比率与总量核验", *markdown_table(issues.round(4)), "",
        "单次进店成本按实际花费/进店量重算。8月17日本店0.79和同行0.56疑似对调，待用户核对；没有自动修改。同行均值的比率可能有独立平台口径，不能仅靠均值相除确认填错。", "",
        "## 分析边界",
        "- 衡量的是曝光到进店，不是进店到成交；无归因成交订单/金额，不能计算成交成本、回本或推广利润。",
        "- 不用全店订单数除推广进店次数作为点金成交率，也不将进店成本称为获客成本。",
        "- 自刷是否贡献推广曝光进店无法识别，不凭三个订单号直接从流量次数扣3。",
        "- 平台补贴退出和顾客端涨价可能影响后续下单；进店率上升也不能否定价格影响下单的假设。",
        "- 8月21/22/24日分商品调价，22日关闭限时赏金推广，另有代运营和投放变化，不能据此单独归因。",
        "- 附近同行均值仅是参考，同业样本、时间权重、曝光位置、客群未知；不把每日均值相加后相除当整个同行市场的真实转化率。",
        "- 截图期间9月1—24日不用于8月计算；截图另列券另花费，是否已包含在实际消耗中须核实，未确认不追加费用。", "",
        "## 本店每日追溯", *markdown_table(data[["日期", *OWN, "本店重算进店率百分数", "本店重算进店成本"]].round(4)), "",
        "## 附近同行原始均值（不汇成全市场）", *markdown_table(peer)]
    path = ROOT/"学习输出/美团点金推广进店效率核对.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(summary.round(4).to_string(index=False))
    print(issues.round(4).to_string(index=False))
    print(path)
    return summary, issues


if __name__ == "__main__":
    main()
