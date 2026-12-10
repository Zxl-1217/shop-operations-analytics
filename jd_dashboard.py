"""京东独立看板，展示已确认的区间结果，不改写其他平台快照。"""

from decimal import Decimal

import pandas as pd
import streamlit as st

from check_jd_balance import main as calculate_balances
from shop_analytics.platform_dashboard import attach_promotion_cost, load_jd_dashboard_daily
from shop_analytics.store import summarize_store_traffic


def display_table(data):
    """data为待展示的DataFrame，列由调用处显式指定。

    返回副本：只把Decimal金额转为浮点数用于网页展示，不修改计算表；
    日期、状态、缺失值和其他字段原样保留。
    """
    result = data.copy()
    for column in result.columns:
        if result[column].dtype == object:
            result[column] = result[column].map(lambda value: float(value) if isinstance(value, Decimal) else value)
    return result


def _amount(value):
    return f"{float(value):,.2f} 元" if pd.notna(value) else "待核验"
@st.cache_data(show_spinner="正在计算京东经营结果…")
def get_jd_results(data_version):
    """
    data_version只用于控制缓存失效。
    OSS数据版本变化后，传入的新版本会触发重新计算。
    """
    orders, daily, monthly = calculate_balances(write_report=False)

    dashboard_daily = load_jd_dashboard_daily()
    dashboard_daily = attach_promotion_cost(
        dashboard_daily,
        daily,
        "门店推广费用",
    )

    return orders, daily, monthly, dashboard_daily

def _render_dashboard_components(selected_dashboard):
    """展示京东与淘宝闪购一致的经营概况、流量和趋势组件。"""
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
    st.caption("人数为所选月份每日数据合计，非月度去重人数；京东日报没有独立下单人数，本页用有效订单作为下单量代理。")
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
    st.info("京东门店日报未提供曝光、进店、下单的新客/老客分层字段，暂时无法计算新老客转化对比。")

    st.subheader("推广费用")
    promotion = selected_dashboard["推广费用"]
    promotion_total = promotion.sum(min_count=1)
    promotion_cards = st.columns(2)
    promotion_cards[0].metric("已计入门店推广费用", _amount(promotion_total))
    promotion_cards[1].metric("费用覆盖天数", f"{int(promotion.notna().sum())}/{len(promotion)} 天")
    promotion_table = selected_dashboard[["日期", "推广费用"]].copy()
    promotion_table["推广费用"] = promotion_table["推广费用"].map(lambda value: float(value) if pd.notna(value) else value)
    st.dataframe(promotion_table, hide_index=True)

    st.subheader("每日有效订单")
    st.line_chart(selected_dashboard, x="日期", y="有效订单")
    st.subheader("每日平台报表收入")
    st.line_chart(selected_dashboard, x="日期", y="平台报表收入")




def render_jd(data_version):
    """无参数；实时读取京东源表，不缓存或写文件。

    使用check_jd_balance.main(False)返回的订单、日度、月度表，完整字段
    见check_jd_balance对应函数说明。只筛选和格式化，不另算财务口径。
    """
    st.sidebar.caption("京东门店：23429767")
    try:
        with st.spinner("正在核验京东数据…"):
            orders, daily, monthly, dashboard_daily = get_jd_results(data_version)
    except (ValueError, OSError, KeyError) as error:
        st.error(f"京东数据计算失败：{error}")
        return
    if monthly.empty:
        st.warning("暂无京东数据。")
        return
    month = st.sidebar.selectbox("月份", monthly["月份"].tolist(), key="jd_month")
    summary = monthly.loc[monthly["月份"].eq(month)].iloc[0]
    selected = daily.loc[daily["日期"].dt.strftime("%Y-%m").eq(month)]

    try:
        # dashboard_daily = load_jd_dashboard_daily()
        # dashboard_daily = attach_promotion_cost(
        #     dashboard_daily,
        #     daily,
        #     "门店推广费用",
        # )
        selected_dashboard = dashboard_daily.loc[
            dashboard_daily["日期"].dt.strftime("%Y-%m").eq(month)
        ].copy()
        if selected_dashboard.empty:
            raise ValueError(f"{month}没有对应的京东日报展示数据")
        _render_dashboard_components(selected_dashboard)
    except (ValueError, OSError, KeyError) as error:
        st.warning(f"京东经营概况或流量组件暂不可用：{error}")

    st.subheader("京东经营余额区间")
    for column, field in zip(st.columns(2), ["余额下限", "余额上限"]):
        value = summary[field]
        column.metric(field, f"{value:,.2f} 元" if pd.notna(value) else "待核验")
    st.caption("已扣食材、包装及门店推广费用；未扣房租、水电、人工等期间费用，不等于净利润。")
    st.caption(f"数据覆盖：{summary['数据天数']}/{summary['应有天数']}天；检查通过：{summary['通过天数']}天；成本纳入订单：{summary['纳入成本订单数']}笔。")
    if summary["月度检查"] != "通过":
        st.warning(summary["月度检查"])
    st.caption(f"缺选菜套餐条目：{summary['区间条目数']}条。余额下限采用成本上限，余额上限采用成本下限，未取中间值。")
    for column, field, label in zip(st.columns(2), ["收入", "门店推广费用"], ["平台报表收入", "门店推广费用"]):
        value = summary[field]
        column.metric(label, f"{value:,.2f} 元" if pd.notna(value) else "待核验")
    st.subheader("每日经营明细")
    fields = ["日期", "有效订单", "纳入成本订单数", "收入", "门店推广费用", "成本下限", "成本上限", "余额下限", "余额上限", "每日检查"]
    configs = {field: st.column_config.NumberColumn(format="%.2f") for field in ["收入", "门店推广费用", "成本下限", "成本上限", "余额下限", "余额上限"]}
    configs["日期"] = st.column_config.DateColumn(format="YYYY-MM-DD")
    st.dataframe(display_table(selected[fields]), hide_index=True, column_config=configs)
    issues = selected.loc[selected["每日检查"].ne("通过"), ["日期", "每日问题", "收入问题"]]
    if not issues.empty:
        st.subheader("待核验日期")
        st.dataframe(issues, hide_index=True)
    with st.expander("订单成本明细"):
        month_orders = orders.loc[orders["日期"].dt.strftime("%Y-%m").eq(month)]
        st.dataframe(display_table(month_orders), hide_index=True, column_config={
            "日期": st.column_config.DateColumn(format="YYYY-MM-DD"),
            "订单成本下限": st.column_config.NumberColumn(format="%.4f"),
            "订单成本上限": st.column_config.NumberColumn(format="%.4f"),
        })
