"""全店新老客下单/入店统计比值；不是严格的进店后转化率。"""

from pathlib import Path

import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_promotion_change import PERIODS

ROOT = Path(__file__).resolve().parent
COUNTS = ["入店人数", "下单人数", "入店新客", "下单新客", "入店老客", "下单老客"]


def compare_customers(raw):
    """raw为美团按天门店表DataFrame，全部所需字段：日期(Timestamp)、
    门店id(str，33128323)、入店人数、下单人数、入店新客、下单新客、
    入店老客、下单老客（六项均非负整数），额外字段不使用。
    使用PERIODS三阶段，必须覆盖8月14日至31日且无重复日期。
    返回(summary, changes, flags)：summary字段阶段、客群、天数、入店人日、
    下单人日、入店客群占比、下单比率；changes字段客群、入店人日变化、
    下单人日变化、下单比率变化百分点、组内比率贡献百分点、结构贡献百分点；
    flags字段日期、客群、入店人数、下单人数，用于标记下单数大于入店数。
    人数逐日累加不是跨日去重；新客老客按平台原定义，不自设首次购买规则。
    平台回复（用户转述）：收藏夹、历史订单、搜索直接下单等路径可能绕过
    入店统计；下单比率是跨统计口径比值，不是进店后转化率。大于100%不截断。
    flags是口径提示而非经营异常，缺数据不补零。
    """
    data = raw[["日期", "门店id", *COUNTS]].copy()
    if data["日期"].isna().any() or data["日期"].duplicated().any() or not data["门店id"].eq("33128323").all():
        raise ValueError("日期或门店异常")
    for col in COUNTS:
        data[col] = pd.to_numeric(data[col], errors="raise")
        if data[col].isna().any() or not (data[col].ge(0) & data[col].mod(1).eq(0)).all():
            raise ValueError("人数缺失或无效")
    for prefix in ["入店", "下单"]:
        if not (data[prefix+"新客"]+data[prefix+"老客"]).eq(data[prefix+"人数"]).all():
            raise ValueError("新老客人数与全店未对平")
    rows, flags = [], []
    for stage, start, end in PERIODS:
        part = data.loc[data["日期"].between(start, end)].sort_values("日期")
        if list(part["日期"]) != list(pd.date_range(start, end)):
            raise ValueError("阶段日期缺失")
        total_visits = int(part["入店人数"].sum())
        for cohort in ["全店", "新客", "老客"]:
            visit_col, buyer_col = ("入店人数", "下单人数") if cohort == "全店" else ("入店"+cohort, "下单"+cohort)
            visits, buyers = int(part[visit_col].sum()), int(part[buyer_col].sum())
            rows.append({"阶段": stage, "客群": cohort, "天数": len(part), "入店人日": visits,
                         "下单人日": buyers, "入店客群占比": visits/total_visits if total_visits else None,
                         "下单比率": buyers/visits if visits else None})
            for _, row in part.loc[part[buyer_col].gt(part[visit_col])].iterrows():
                flags.append({"日期": row["日期"], "客群": cohort, "入店人数": row[visit_col], "下单人数": row[buyer_col]})
    summary = pd.DataFrame(rows)
    changes = []
    for cohort in ["全店", "新客", "老客"]:
        before = summary.loc[summary["阶段"].eq("关闭前") & summary["客群"].eq(cohort)].iloc[0]
        after = summary.loc[summary["阶段"].eq("关闭后") & summary["客群"].eq(cohort)].iloc[0]
        available = pd.notna(before["下单比率"]) and pd.notna(after["下单比率"])
        within = (after["下单比率"]-before["下单比率"])*(before["入店客群占比"]+after["入店客群占比"])/2*100 if available and cohort != "全店" else None
        mix = (after["入店客群占比"]-before["入店客群占比"])*(before["下单比率"]+after["下单比率"])/2*100 if available and cohort != "全店" else None
        changes.append({"客群": cohort, "入店人日变化": after["入店人日"]-before["入店人日"],
                        "下单人日变化": after["下单人日"]-before["下单人日"],
                        "下单比率变化百分点": (after["下单比率"]-before["下单比率"])*100 if available else None,
                        "组内比率贡献百分点": within, "结构贡献百分点": mix})
    changes = pd.DataFrame(changes)
    components = changes.loc[changes["客群"].ne("全店"), ["组内比率贡献百分点", "结构贡献百分点"]]
    if components.notna().all().all() and abs(components.sum().sum()-changes.iloc[0]["下单比率变化百分点"]) > 1e-8:
        raise ValueError("全店比率变化分解未对平")
    return summary, changes, pd.DataFrame(flags, columns=["日期", "客群", "入店人数", "下单人数"])


def main():
    """无参数，只读8月门店CSV，生成Markdown，不修改账本或补充资料。"""
    paths = sorted((ROOT/"源数据报表/2026-08/门店报表/美团外卖").glob("*按天.csv"))
    data = pd.concat([pd.read_csv(p, encoding="gb18030", dtype={"门店id": str}) for p in paths], ignore_index=True)
    data["日期"] = pd.to_datetime(data["日期"].astype(str), format="%Y%m%d")
    summary, changes, flags = compare_customers(data)
    display = summary.copy()
    for col in ["入店客群占比", "下单比率"]:
        display[col] = display[col].map(lambda x: f"{x:.2%}" if pd.notna(x) else "不可计算")
    lines = ["# 美团全店新老客下单比率比较", "",
        "重要：本报告的下单比率仅为下单人日/记录入店人日，是描述性统计比值，不是严格的进店后下单转化率。",
        "前期8月14—20日；过渡期8月21—24日；后期8月25—31日。按人数逐日累加后求比率，不平均每天转化率。", "",
        "## 客群结果", *markdown_table(display), "",
        "## 后期减前期", *markdown_table(changes.round(4)), "",
        "新老客两项组内贡献与两项结构贡献之和等于全店比率变化。采用对称分解，是统计恒等式而非因果归因。", "",
        "## 平台人数口径提示", *markdown_table(flags), "",
        "据用户转述的美团平台回复：收藏夹、历史订单、搜索直接下单等路径可能绕过入店统计，因此下单人数可能超过入店人数，属于正常统计现象。本表只作口径提示，不判经营异常、不修改原数、不截断100%。具体日期各路径人数仍未知。",
        "## 限制",
        "- 原始全店流量，非点金专属。不能用本表反推点金成交成本或投产回报。",
        "- 无用户级明细，不能按三个自刷订单简单扣三个人数，无法精确剔除自刷访问影响。",
        "- 人日不是整期独立客户数；新老客沿用平台划分，当前未获取完整定义。",
        "- 同客群前后不是同一批顾客；老客下降不等于已证实熟客流失或认定某个顾客因涨价放弃。",
        "- 比值变化还受绕过入店统计的下单路径占比影响，即使某天比值低于100%也不说明分子分母属于同一漏斗。原先关于进店后放弃增加的推断不能由此表成立。",
        "- 同期分商品补贴取消和调价、限时赏金推广关闭、代运营等变化同时发生，只能作为价格假设的观察线索。",
        "- 下一步在可得范围检查调价商品的真实销量、订单占比及更长时段；只有取得同一渠道、同一人群的浏览到成交数据才能计算严格转化率，避免据此表直接改价格。", "",
        "## 来源", *[str(p.relative_to(ROOT)) for p in paths]]
    path = ROOT/"学习输出/美团全店新老客下单比率比较.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(display.to_string(index=False))
    print(changes.round(4).to_string(index=False))
    print(flags.to_string(index=False))
    print(path)
    return summary, changes, flags


if __name__ == "__main__":
    main()
