"""美团独立展示入口，沿用核对版计算，不改写淘宝结果快照。"""

from decimal import Decimal

import pandas as pd
import streamlit as st

from check_meituan_balance import main as calculate_balances


def render_meituan():
    """无参数；读取当前源文件，展示日表和月表，不缓存或写入结果文件。

    日表、月表完整字段见check_meituan_balance中的两个汇总函数说明。
    此函数只筛选和格式化展示，不重新定义收入、成本或余额计算口径。
    """
    st.sidebar.caption("美团门店：33128323")
    try:
        with st.spinner("正在核验美团数据…"):
            daily, monthly = calculate_balances(write_report=False)
    except (ValueError, OSError, KeyError) as error:
        st.error(f"美团数据计算失败：{error}")
        return
    if monthly.empty:
        st.warning("暂无美团数据。")
        return
    month = st.sidebar.selectbox("月份", monthly["月份"].tolist(), key="meituan_month")
    summary = monthly.loc[monthly["月份"].eq(month)].iloc[0]
    selected = daily.loc[daily["日期"].dt.strftime("%Y-%m").eq(month)].copy()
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
