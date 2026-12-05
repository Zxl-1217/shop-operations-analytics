"""取消补贴商品的真实出餐销量观察，不将销售变化等同价格因果。"""

from pathlib import Path

import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_campaign import TARGETS
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import assign_business_dates
from check_meituan_promotion_change import PERIODS
from shop_analytics.meituan_exclusions import exclusion_reasons

ROOT = Path(__file__).resolve().parent
REPRICED = {"鳗鱼套餐", "猪排套餐", "超级自选双拼"}


def summarize_sales(items, orders):
    """items：每条商品一行DataFrame，全部必需字段：订单编号(str)、条目序号、
    商品名称(str)、数量(正整数)。orders：每笔真实已出餐订单一行，全部字段：
    订单编号(str)、经营归属日期(Timestamp)。两表须覆盖同一订单集合且无重复。
    排除自刷、取消、确认未出餐退款由调用方完成；不按商品缺选菜删除订单。
    返回(summary, detail)。summary全部字段：阶段、商品组、天数、真实出餐订单数、
    销售份数、日均销售份数、涉及订单数、订单占比。detail保留items并新增经营归属日期、商品组。
    名称别名沿用TARGETS；三类调价商品另作去重合计，双人餐是非调价参照而非实验对照。
    销售份数为购买数量，不拆套餐组件；不同组订单可重叠，不能直接累加订单占比。
    """
    data = items[["订单编号", "条目序号", "商品名称", "数量"]].copy()
    base = orders[["订单编号", "经营归属日期"]].copy()
    if data.isna().any().any() or base.isna().any().any() or base["订单编号"].duplicated().any() or data.duplicated(["订单编号", "条目序号"]).any():
        raise ValueError("订单或条目缺失重复")
    if set(data["订单编号"]) != set(base["订单编号"]):
        raise ValueError("商品与订单覆盖不一致")
    data["数量"] = pd.to_numeric(data["数量"], errors="raise")
    if not (data["数量"].gt(0) & data["数量"].mod(1).eq(0)).all():
        raise ValueError("数量须为正整数")
    data = data.merge(base, on="订单编号", validate="many_to_one")
    data["商品组"] = data["商品名称"].map(lambda n: TARGETS[n][0] if n in TARGETS else "其他商品")
    rows = []
    for stage, start, end in PERIODS:
        period_orders = base.loc[base["经营归属日期"].between(start, end)]
        period = data.loc[data["经营归属日期"].between(start, end)]
        denominator, days = len(period_orders), len(pd.date_range(start, end))
        for group in ["鳗鱼套餐", "猪排套餐", "超级自选双拼", "三类调价商品合计", "双人餐", "其他商品"]:
            selected = period.loc[period["商品组"].isin(REPRICED)] if group == "三类调价商品合计" else period.loc[period["商品组"].eq(group)]
            quantity, count = int(selected["数量"].sum()), selected["订单编号"].nunique()
            rows.append({"阶段": stage, "商品组": group, "天数": days, "真实出餐订单数": denominator,
                         "销售份数": quantity, "日均销售份数": quantity/days,
                         "涉及订单数": count, "订单占比": count/denominator if denominator else None})
    return pd.DataFrame(rows), data


def main():
    """无参数。读取核验商品和订单，输出Markdown及逐条追溯，不修改原账。"""
    items, raw = read_items(False)
    assigned = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    real = assigned.loc[assigned["订单状态"].eq("已完成") & exclusion_reasons(assigned).eq("")]
    real = real.loc[real["经营归属日期"].between("2026-08-14", "2026-08-31"), ["订单编号", "经营归属日期"]]
    summary, detail = summarize_sales(items.loc[items["订单编号"].isin(real["订单编号"])], real)
    before = summary.loc[summary["阶段"].eq("关闭前")].set_index("商品组")
    after = summary.loc[summary["阶段"].eq("关闭后")].set_index("商品组")
    comparison = pd.DataFrame({"前期份数": before["销售份数"], "后期份数": after["销售份数"],
        "份数变化": after["销售份数"]-before["销售份数"],
        "前期涉及订单": before["涉及订单数"], "后期涉及订单": after["涉及订单数"],
        "前期订单占比": before["订单占比"], "后期订单占比": after["订单占比"],
        "占比变化百分点": (after["订单占比"]-before["订单占比"])*100}).reset_index()
    display = comparison.copy()
    for col in ["前期订单占比", "后期订单占比"]:
        display[col] = display[col].map(lambda v: f"{v:.2%}" if pd.notna(v) else "不可计算")
    lines = ["# 美团取消补贴商品真实销量核对", "",
        "前期8月14—20日，过渡期8月21—24日，后期8月25—31日。商品名称及购买数量来自已核验订单明细。", "",
        "## 前后比较", *markdown_table(display.round({"占比变化百分点": 4})), "",
        "订单占比分母是同期真实已出餐订单，排除取消、自刷及已确认未出餐退款；不同于前文平台有效订单扣自刷的口径。", "",
        "## 三阶段全量", *markdown_table(summary), "",
        "## 事件与解释",
        "- 鳗鱼套餐：8月21日18:10:33起平台5元补贴退出，基础售价20.8升25.8元。",
        "- 猪排套餐：8月22日20:06:51起平台4元补贴退出，基础售价19.9升23.9元。",
        "- 超级自选双拼：8月24日12:13:46起平台2元补贴退出，基础售价17.9升19.9元。",
        "- 以上是用户确认的变更；主比较避开所有变更当天，不凭日期断言每条商品都享受同一优惠。",
        "- 双人餐只指【随心配双人餐】自选主食2份+小吃自选×3，不包含【超值自选】双人餐。其同期未确认取消补贴，单列观察，不作因果对照组。",
        "- 同一订单可以买多类商品，因此涉及订单数不能跨组简单相加；三类合计按订单号去重。销量为销售份数，不是套餐组件数量。",
        "- 缺选菜套餐仍可识别套餐本身，不推断具体小吃或加价选项；名称別名依照已确认映射合并。",
        "- 所有购买这些商品的真实订单均统计，不限神抢手标记；无浏览分母，不能称为商品转化率或价格弹性。",
        "- 同期推广、总流量、客群变化都可能影响销量。份数下降且占比下降只能作为进一步核验线索，不直接证明调价导致下降。", "",
        "## 调价商品逐条追溯", *markdown_table(detail.loc[detail["商品组"].isin(REPRICED)].sort_values(["经营归属日期", "订单编号"]))]
    path = ROOT/"学习输出/美团取消补贴商品真实销量核对.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(display.to_string(index=False))
    print(summary.to_string(index=False))
    print(path)
    return comparison, summary


if __name__ == "__main__":
    main()
