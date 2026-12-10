"""同一实体门店的三平台余额及共同费用展示。"""

import pandas as pd
import streamlit as st

from check_same_store_expenses import load_expense_results
from jd_dashboard import display_table

@st.cache_data(show_spinner="正在计算同店汇总…")
def get_same_store_results(data_version):
    """
    data_version只用于控制缓存失效。
    OSS数据版本变化后会重新计算。
    """
    return load_expense_results()

def render_same_store(data_version):
    """无参数；读取三平台月表、费用明细和扣费结果，只筛选展示，不写文件。

    输入由load_expense_results提供，全部字段见其引用的三个数据函数。
    缺平台、非完整月份或费用缺失时保留待核验，不展示部分平台合计为全店余额。
    """
    st.sidebar.caption("同一实体门店 · 三个平台")
    try:
        with st.spinner("正在核验三平台余额及共同费用…"):
            platforms, expenses, results = get_same_store_results(data_version)
    except (ValueError, OSError, KeyError) as error:
        st.error(f"同店汇总不可用：{error}")
        return
    if results.empty:
        st.warning("暂无同店月度数据。")
        return
    month = st.sidebar.selectbox("月份", results["月份"].tolist(), key="same_store_month")
    row = results.loc[results["月份"].eq(month)].iloc[0]
    st.subheader("同店月度余额")
    st.caption("已扣各平台食材、包装及推广；共同期间费用按整店每月只扣一次。")
    st.subheader("扣已记录期间费用后")
    for column, field, label in zip(st.columns(2), ["扣已记录费用后余额下限", "扣已记录费用后余额上限"], ["余额下限", "余额上限"]):
        value = row[field]
        column.metric(label, f"{value:,.2f} 元" if pd.notna(value) else "待核验")
    st.caption("标准成本区间，未取中点；未确认所有税费、损耗、折旧等费用完整，不等同于净利润或现金结余。")
    if row["结果检查"] != "可计算（仅扣已记录费用）":
        messages = [str(row[c]) for c in ["问题说明", "费用问题"] if pd.notna(row[c]) and str(row[c])]
        st.warning("；".join(messages) or row["结果检查"])
    if row["推广估算天数"]:
        st.warning(f"本月美团推广包含{int(row['推广估算天数'])}天授权估算，非实际消耗记录。")
    selected_expenses = expenses.loc[expenses["月份"].eq(month)]
    if selected_expenses["金额口径"].str.contains("平均分摊", na=False).any():
        st.caption("水电费484元为平均分摊金额，非当月实际账单。")
    st.subheader("三平台余额与共同费用")
    for column, field, label in zip(st.columns(3), ["同店余额下限", "同店余额上限", "已记录期间费用合计"], ["扣期间费用前下限", "扣期间费用前上限", "已记录期间费用"]):
        value = row[field]
        column.metric(label, f"{value:,.2f} 元" if pd.notna(value) else "待核验")
    st.caption(f"完整有效平台：{int(row['可汇总平台数'])}/3；期间费用合计仅为已记录金额，缺项不按零处理。")
    st.dataframe(display_table(platforms.loc[platforms["月份"].eq(month)]), hide_index=True)
    st.subheader("共同期间费用明细")
    fields = ["费用项目", "金额", "计入金额", "金额口径", "费用记录检查", "费用记录问题"]
    st.dataframe(display_table(selected_expenses[fields]), hide_index=True)
