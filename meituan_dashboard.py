"""美团独立展示入口，沿用核对版计算，不改写淘宝结果快照。"""

from decimal import Decimal

import pandas as pd
import streamlit as st

from check_meituan_balance import main as calculate_balances
from shop_analytics.platform_dashboard import (
    attach_promotion_cost,
    load_meituan_dashboard_daily,
)
from shop_analytics.store import summarize_customer_traffic, summarize_store_traffic


def _amount(value):
    return f"{float(value):,.2f} 元" if pd.notna(value) else "待核验"


def _render_dashboard_components(selected_dashboard):
    """展示美团与淘宝闪购一致的月度经营、流量和趋势组件。"""
    st.subheader("月度经营概况")
    orders = selected_dashboard["有效订单"].sum()
    income = selected_dashboard["平台报表收入"].sum()
    average = income / orders if orders else None
    cards = st.columns(3)
    cards[0].metric("有效订单数", f"{orders:,.0f} 笔")
    cards[1].metric("平台报表收入", f"{income:,.2f} 元")
    cards[2].metric("单均收入", f"{average:,.2f} 元/单" if average is not None else "暂无")
    st.caption("平台报表收入尚未扣除食材、包装、推广及期间费用，不等于利润。")

    st.subheader("流量转化")
    st.caption("人数为所选月份每日数据合计，非月度去重人数；下单转化率不等于复购率。")
    traffic = summarize_store_traffic(selected_dashboard)
    traffic_cards = st.columns(3)
    for column, field, label in zip(
        traffic_cards,
        ["曝光人数", "进店人数", "下单人数"],
        ["曝光人数（日累计）", "进店人数（日累计）", "下单人数（日累计）"],
    ):
        column.metric(label, f"{traffic[field]:,.0f}")
    rate_cards = st.columns(2)
    rate_cards[0].metric("进店转化率", f"{traffic['进店转化率']:.2%}" if traffic["进店转化率"] is not None else "暂无")
    rate_cards[1].metric("下单转化率", f"{traffic['下单转化率']:.2%}" if traffic["下单转化率"] is not None else "暂无")

    st.subheader("新老客转化对比")
    customer_traffic = summarize_customer_traffic(selected_dashboard)
    st.dataframe(
        customer_traffic.style.format(
            {
                "曝光人数": "{:,.0f}",
                "进店人数": "{:,.0f}",
                "下单人数": "{:,.0f}",
                "进店转化率": "{:.2%}",
                "下单转化率": "{:.2%}",
            }
        ),
        hide_index=True,
    )

    st.subheader("推广费用")
    promotion = selected_dashboard["推广费用"]
    promotion_total = promotion.sum(min_count=1)
    promotion_cards = st.columns(2)
    promotion_cards[0].metric("已计入点金推广费用", _amount(promotion_total))
    promotion_cards[1].metric("费用覆盖天数", f"{int(promotion.notna().sum())}/{len(promotion)} 天")
    if selected_dashboard["是否推广估算"].fillna(False).any():
        st.warning("本月部分点金推广费用按已确认规则估算，详见余额明细中的推广费用依据。")
    promotion_table = selected_dashboard[["日期", "推广费用", "是否推广估算"]].copy()
    promotion_table["推广费用"] = promotion_table["推广费用"].map(lambda value: float(value) if pd.notna(value) else value)
    st.dataframe(promotion_table, hide_index=True)

    st.subheader("每日有效订单")
    st.line_chart(selected_dashboard, x="日期", y="有效订单")
    st.subheader("每日平台报表收入")
    st.line_chart(selected_dashboard, x="日期", y="平台报表收入")


@st.cache_data(show_spinner="正在计算美团经营结果…")
def get_meituan_results(data_version):
    # data_version用于控制缓存失效
    daily, monthly = calculate_balances(write_report=False)

    dashboard_daily = load_meituan_dashboard_daily()
    dashboard_daily = attach_promotion_cost(
        dashboard_daily,
        daily,
        "点金推广计入费用",
    )

    daily_promotion = daily.set_index("日期")["是否推广估算"]
    dashboard_daily["是否推广估算"] = dashboard_daily["日期"].map(
        daily_promotion
    )

    return daily, monthly, dashboard_daily

def render_meituan(data_version):
    """无参数；读取当前源文件，展示日表和月表，不缓存或写入结果文件。

    日表、月表完整字段见check_meituan_balance中的两个汇总函数说明。
    此函数只筛选和格式化展示，不重新定义收入、成本或余额计算口径。
    """
    st.sidebar.caption("美团门店：33128323")
    try:
        with st.spinner("正在核验美团数据…"):
            daily, monthly, dashboard_daily = get_meituan_results(data_version)
    except (ValueError, OSError, KeyError) as error:
        st.error(f"美团数据计算失败：{error}")
        return
    if monthly.empty:
        st.warning("暂无美团数据。")
        return
    month = st.sidebar.selectbox("月份", monthly["月份"].tolist(), key="meituan_month")
    summary = monthly.loc[monthly["月份"].eq(month)].iloc[0]
    selected = daily.loc[daily["日期"].dt.strftime("%Y-%m").eq(month)].copy()

    try:
        # dashboard_daily = load_meituan_dashboard_daily()
        # dashboard_daily = attach_promotion_cost(
        #     dashboard_daily,
        #     daily,
        #     "点金推广计入费用",
        # )
        # dashboard_daily["是否推广估算"] = dashboard_daily["日期"].map(
        #     daily.set_index("日期")["是否推广估算"]
        # )
        selected_dashboard = dashboard_daily.loc[
            dashboard_daily["日期"].dt.strftime("%Y-%m").eq(month)
        ].copy()
        if selected_dashboard.empty:
            raise ValueError(f"{month}没有对应的美团日报展示数据")
        _render_dashboard_components(selected_dashboard)
    except (ValueError, OSError, KeyError) as error:
        st.warning(f"美团经营概况或流量组件暂不可用：{error}")

    st.subheader("美团经营余额区间")
    left, right = st.columns(2)
    for column, field, label in [(left, "余额下限", "余额下限"), (right, "余额上限", "余额上限")]:
        value = summary[field]
        column.metric(label, f"{value:,.2f} 元" if pd.notna(value) else "待核验")
    st.caption("已扣食材、包装、点金推广及自刷实际费用；自刷不计食材包装成本。未扣共同期间费用，不等于净利润。")
    st.caption(f"自刷订单：{int(summary['自刷订单数'])}笔；自刷直接费用：{summary['自刷直接费用']:.2f}元，已包含在余额中，不重复扣除。")
    st.caption(f"统计期间：{summary['统计起日']:%Y-%m-%d} 至 {summary['统计止日']:%Y-%m-%d}；可计算天数：{summary['可计算天数']}/{summary['数据天数']}。")
    if summary["月度状态"] != "完整月份":
        st.warning(summary["月度状态"])
    if summary["推广估算天数"]:
        st.warning(f"本期有{int(summary['推广估算天数'])}天推广费用按已确认规则估算，并非实际消耗记录。")
    st.caption(f"缺选菜套餐条目：{int(summary['缺选菜套餐条目数'])}条。余额下限采用成本上限，余额上限采用成本下限，未取中间值。")
    columns = st.columns(2)
    for column, field, label in [(columns[0], "经营调整后收入", "经营调整后收入"), (columns[1], "点金推广计入费用", "点金推广计入费用")]:
        value = summary[field]
        column.metric(label, f"{value:,.2f} 元" if pd.notna(value) else "待核验")
    st.subheader("每日经营明细")
    fields = ["日期", "真实有效订单", "纳入成本订单数", "报表原始收入", "主账户充值加回金额", "充值还原后收入", "自刷本人实付", "自刷直接费用", "经营调整后收入", "点金推广计入费用", "是否推广估算", "成本下限", "成本上限", "余额下限", "余额上限", "核对状态"]
    display = selected[fields].copy()
    for field in fields:
        if field not in ["日期", "核对状态", "是否推广估算"]:
            display[field] = display[field].map(lambda value: float(value) if isinstance(value, Decimal) else value)
    st.dataframe(display, hide_index=True)
    issues = selected.loc[selected["核对状态"].ne("可计算"), ["日期", "核对问题", "收入问题"]]
    if not issues.empty:
        st.subheader("待核验日期")
        st.dataframe(issues, hide_index=True)
