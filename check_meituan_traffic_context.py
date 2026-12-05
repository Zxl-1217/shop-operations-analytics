"""点金效率核验的全店流量背景，非点金归因效果。"""

from pathlib import Path

import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_promotion_change import PERIODS

ROOT = Path(__file__).resolve().parent
COUNTS = ["曝光人数", "入店人数", "下单人数"]


def summarize_funnel(data, start, end):
    """data为美团门店每日DataFrame，全部必需字段为日期(Timestamp)、门店id
    (字符串33128323)、曝光人数、入店人数、下单人数(非负整数)。额外列忽略。
    start/end为含首尾日期字符串。返回dict全部字段：天数、曝光人日、入店人日、
    下单人日、入店率、下单率。人数按日累加，非跨日去重客户数；比率用合计
    人日相除，分母零返回None，不平均每天转化率，不按自刷订单数扣下单人数。
    """
    if not data["门店id"].eq("33128323").all() or data["日期"].isna().any() or data["日期"].duplicated().any():
        raise ValueError("门店或日期异常")
    group = data.loc[data["日期"].between(start, end)].sort_values("日期").copy()
    if pd.Timestamp(end) < pd.Timestamp(start) or list(group["日期"]) != list(pd.date_range(start, end)):
        raise ValueError("日期范围不完整")
    for col in COUNTS:
        group[col] = pd.to_numeric(group[col], errors="raise")
        if group[col].isna().any() or not (group[col].ge(0) & group[col].mod(1).eq(0)).all():
            raise ValueError("流量人数缺失或无效")
    exposure, visits, buyers = [int(group[c].sum()) for c in COUNTS]
    return {"天数": len(group), "曝光人日": exposure, "入店人日": visits, "下单人日": buyers,
            "入店率": visits/exposure if exposure else None,
            "下单率": buyers/visits if visits else None}


def main():
    """无参数，读取8月美团门店日报，写背景与待补清单，返回三阶段漏斗。"""
    paths = sorted((ROOT/"源数据报表/2026-08/门店报表/美团外卖").glob("*按天.csv"))
    if not paths:
        raise ValueError("缺少8月门店日报")
    data = pd.concat([pd.read_csv(p, encoding="gb18030", dtype={"门店id": str}) for p in paths], ignore_index=True)
    data["日期"] = pd.to_datetime(data["日期"].astype(str), format="%Y%m%d")
    result = pd.DataFrame([{"阶段": stage, **summarize_funnel(data, start, end)} for stage, start, end in PERIODS])
    display = result.copy()
    for col in ["入店率", "下单率"]:
        display[col] = display[col].map(lambda v: f"{v:.2%}" if pd.notna(v) else "不可计算")
    lines = ["# 点金核验：全店流量背景及待补数据", "",
        "现有8月门店日报提供全店曝光人数、入店人数和下单人数，不是点金专属流量。没有将所有订单归功于点金。", "",
        "## 三阶段全店漏斗", *markdown_table(display), "",
        "前期8月14—20日；过渡期8月21—24日；后期8月25—31日。每天人数累加标为人日，不能当作整期去重客户。",
        "人数原报表可能含自刷访问和下单，但没有用户级去重映射，不能简单扣三笔订单作为人数修正。此表不是剔刷后的精确转化率。", "",
        "## 用户提出的解释及事件边界",
        "用户认为顾客端涨价是订单下降的重要原因，作为待核验经营假设保留，不预设因果。",
        "鳗鱼套餐8月21日18:10:33、猪排套餐8月22日20:06:51、双拼饭8月24日12:13:46起发生已确认平台补贴退出和售价调整；并非所有商品都在21日同时调价。",
        "8月22日又关闭了赏金联盟限时50%推广，具体时刻未知，常规6%仍开启。流量来源、报价和推广同时变化，不能用一组前后数据识别各自因果。", "",
        "## 请补充点金原始数据",
        "优先完整2026年8月，最低8月14日至31日，门店33128323；按日导出，保留原字段、表头和指标说明，不手工对齐成门店日报。",
        "- 日期、门店编码、推广计划/模式、实际消耗。",
        "- 推广曝光、推广点击，区分人数与次数。",
        "- 推广归因成交订单数、成交金额；可导出时附订单号，以核查三笔自刷。",
        "- 推广新客成交数（如有），保留平台新客定义。",
        "- 指标归因窗口、按点击日还是成交日统计、退款是否扣除、成交金额包含哪些费用。截图说明也可。",
        "- 如有预算、出价、投放时段、推广策略变更记录，一并保留，不能把未记录视为没变化。", "",
        "## 数据齐全后再计算",
        "点击率=同口径点击/曝光；平均点击成本=消耗/点击；归因成交成本=消耗/归因成交订单。",
        "归因成交金额/消耗仅为平台口径投产比，不是净利润；归因订单不等于增量订单。",
        "若无法下载历史点金归因数据，则明确该项不可核验，不能用全店转化率或费用/全店订单替代。", "",
        "## 原始来源", *[str(p.relative_to(ROOT)) for p in paths]]
    path = ROOT/"学习输出/点金核验_全店流量背景及待补数据.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(display.to_string(index=False))
    print(path)
    return result


if __name__ == "__main__":
    main()
