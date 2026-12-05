"""京东独立看板，展示已确认的区间结果，不改写其他平台快照。"""

from decimal import Decimal

import pandas as pd
import streamlit as st

from check_jd_balance import main as calculate_balances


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


def render_jd():
    """无参数；实时读取京东源表，不缓存或写文件。

    使用check_jd_balance.main(False)返回的订单、日度、月度表，完整字段
    见check_jd_balance对应函数说明。只筛选和格式化，不另算财务口径。
    """
    st.sidebar.caption("京东门店：23429767")
    try:
        with st.spinner("正在核验京东数据…"):
            orders, daily, monthly = calculate_balances(write_report=False)
    except (ValueError, OSError, KeyError) as error:
        st.error(f"京东数据计算失败：{error}")
        return
    if monthly.empty:
        st.warning("暂无京东数据。")
        return
    month = st.sidebar.selectbox("月份", monthly["月份"].tolist(), key="jd_month")
    summary = monthly.loc[monthly["月份"].eq(month)].iloc[0]
    selected = daily.loc[daily["日期"].dt.strftime("%Y-%m").eq(month)]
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
