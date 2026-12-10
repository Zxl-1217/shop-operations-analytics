import streamlit as st
import pandas as pd
from shop_analytics.config import SOURCE_DIR,SUPPLEMENT_FILE
from shop_analytics.store import load_store_daily,summarize_store_monthly,summarize_store_traffic,summarize_customer_traffic
from shop_analytics.expenses import read_promotion_daily,merge_promotion
from shop_analytics.orders import load_orders
from shop_analytics.reconciliation import reconcile_orders
from shop_analytics.oss_data import OSSDataError, sync_oss_data
from datetime import datetime
from shop_analytics.config import OUTPUT_DIR
import json
from shop_analytics.snapshots import input_signature, file_hash

st.set_page_config(page_title="店铺经营看板",layout="wide")
st.title("店铺经营看板")


def _read_oss_secrets():
    """读取 [oss] 配置；本地没有 secrets.toml 时返回 None。"""
    try:
        section = st.secrets.get("oss")
    except FileNotFoundError:
        return None
    return dict(section) if section else None


try:
    DATA_VERSION = sync_oss_data(_read_oss_secrets())
except OSSDataError as error:
    st.error(f"数据准备失败：{error}")
    st.info("本地运行请准备源数据；部署到 Streamlit Cloud 请在 App settings → Secrets 配置 [oss]。")
    st.stop()


@st.cache_resource(show_spinner="正在生成平台结果快照…")
def ensure_taobao_snapshot(data_version):
    """云端首次启动时生成淘宝页面需要的月度余额快照。

    data_version来自OSS Secrets。修改OSS中的数据后，更新data_version并重启应用，
    Streamlit会使缓存失效并重新运行main.py。没有OSS配置的本地运行仍沿用手动运行main.py的方式。
    """
    from main import main as calculate_taobao

    calculate_taobao()
    return True


# OSS 模式下容器没有GitHub中被忽略的分析输出，需要先计算一次；本地模式保持原工作流。
if DATA_VERSION != "local":
    try:
        ensure_taobao_snapshot(DATA_VERSION)
    except (ValueError, OSError, KeyError) as error:
        st.error(f"淘宝闪购结果快照生成失败：{error}")
        st.stop()

platform = st.sidebar.selectbox("平台", ["淘宝闪购", "美团外卖", "京东外卖", "同店汇总"])
if platform == "同店汇总":
    from same_store_dashboard import render_same_store
    render_same_store(DATA_VERSION)
    st.stop()
if platform == "美团外卖":
    from meituan_dashboard import render_meituan
    render_meituan(DATA_VERSION)
    st.stop()
if platform == "京东外卖":
    from jd_dashboard import render_jd
    render_jd(DATA_VERSION)
    st.stop()

# 复用已经完成的数据读取和校验
files = sorted(SOURCE_DIR.glob("2026-*/门店报表/*按天.xlsx"))

try:
    daily = load_store_daily(files)
except (ValueError,OSError) as error:
    st.error(f"数据读取失败：{error}")
    st.stop()

if daily.empty:
    st.warning("报表没有数据")
    st.stop()

# 先选门店，再选月份，避免不同门店的数据混在一起
# unique只去重不排序
store_id = st.sidebar.selectbox(
    "门店编号",sorted(daily["门店编号"].unique())
)
# 获取所有门店日报表数据的拷贝
store_daily = daily.loc[daily["门店编号"] == store_id].copy()
monthly = summarize_store_monthly(store_daily)
month = st.sidebar.selectbox("月份", monthly["月份"].tolist())

selected = store_daily.loc[
    store_daily["日期"].dt.strftime("%Y-%m") == month
]
# 获取筛选框所选月份的经营数据
summary = monthly.loc[monthly["月份"] == month].iloc[0]

"""每个月经营概况总览，在页面标题”店铺经营看板“正下方以卡片图的形式展示"""
# left, middle, right = st.columns(3)
# left.metric("有效订单", f"{summary['有效订单']:.0f} 笔")
# middle.metric("平台报表收入", f"{summary['收入']:,.2f} 元")
# average = summary["单均收入"]
# right.metric(
#     "单均收入",
#     f"{average:.2f} 元/单" if summary["有效订单"] > 0 else "暂无",
# )

# 找“上一个自然月”，例如2026-08的上月是22026-07
previous_month = str(pd.Period(month,freq="M") - 1)
previous_rows = monthly.loc[monthly["月份"] == previous_month]

previous = None
# 如果上一个自然月汇总数据不为空，就将数据保存到previous中
if not previous_rows.empty:
    previous = previous_rows.iloc[0]

# 两个月都覆盖完整月份，才比较月度总量
can_compare = (
    previous is not None
    and summary["数据天数"] == pd.Period(month,freq="M").days_in_month
    and previous["数据天数"]
    == pd.Period(previous_month,freq="M").days_in_month
)

def calculate_delta(column):
    """计算所选指标的环比；无法比较时不显示。"""
    if not can_compare:
        return None

    current_value = summary[column]
    previous_value = previous[column]

    if pd.isna(current_value) or pd.isna(previous_value):
        return None
    if previous_value <= 0:
        return None

    change = current_value/previous_value - 1
    return f"{change:+.2%}较上月"

left,middle,right = st.columns(3)
left.metric(
    "有效订单",
    f"{summary['有效订单']:.0f}笔",
    delta = calculate_delta("有效订单")
)
middle.metric(
    "平台报表收入",
    f"{summary['收入']:,.2f}元",
    delta = calculate_delta("收入")
)
average = summary["单均收入"]
right.metric(
    "单均收入",
    f"{average:.2f}元/单" if pd.notna(average) else "暂无",
    delta = calculate_delta("单均收入")
)
st.caption("平台报表收入尚未扣除食材、包装、推广及期间费用，不等于利润。")


st.subheader("流量转化")
st.caption("人数为所选月份的日表累计值，非整月去重人数。")

try:
    traffic = summarize_store_traffic(selected)
except ValueError as error:
    st.error(f"流量分析不可用：{error}")
else:
    columns = st.columns(3)
    for column,name in zip(columns,["曝光人数","进店人数","下单人数"]):
        column.metric(f"{name}（日累计）",f"{traffic[name]:,.0f}")

    columns = st.columns(2)
    for column,name in zip(columns,["进店转化率","下单转化率"]):
        value = traffic[name]
        column.metric(name,f"{value:.2%}" if value is not None else "暂无")

st.subheader("新老客转化对比")
st.caption("按平台新老客标签统计，人数为日累计；下单转化率不等于复购率。")

try:
    customer_traffic = summarize_customer_traffic(selected)
except ValueError as error:
    st.error(f"新老客分析不可用：{error}")
else:
    st.dataframe(
        #.style.format() 只控制显示格式，计算时仍保留数值类型
        customer_traffic.style.format({
            "曝光人数": "{:,.0f}",
            "进店人数": "{:,.0f}",
            "下单人数": "{:,.0f}",
            "进店转化率": "{:.2%}",
            "下单转化率": "{:.2%}",
        }, na_rep="暂无"),
        hide_index=True,
    )



st.subheader("推广费用")
try:
    promotion = read_promotion_daily(SUPPLEMENT_FILE)
    selected_costs = merge_promotion(selected, promotion)
except (ValueError,OSError) as error:
    st.error(f"推广费用分析不可用：{error}")
else:
    total_days = len(selected_costs)
    recorded_days = int(selected_costs["推广费用"].notna().sum())#.notna() 会把0元算作已记录
    missing_days = total_days - recorded_days
    # 完全没有记录时，合计保持缺失，不显示为0元
    recorded_cost = selected_costs["推广费用"].sum(min_count=1)

    left, right = st.columns(2)
    left.metric(
        "已记录推广费用",
        f"{recorded_cost:,.2f}元" if pd.notna(recorded_cost) else "暂无",#.notna()会把0元算作已记录
    )
    right.metric(
        "费用覆盖天数",f"{recorded_days}/{total_days} 天"
    )

    if missing_days > 0:
        st.warning(
            f"所选门店数据中有{missing_days}天未记录推广费用，"
            "当前金额仅为已记录部分。"
        )
        missing_days = selected_costs.loc[
            selected_costs["推广费用"].isna(),["日期"]
        ]
        st.dataframe(missing_days,hide_index=True)
    else:
        st.success("所选门店日期均有推广费用记录。")

    st.dataframe(
        selected_costs[["日期","推广费用"]].style.format(
            {"推广费用":"{:02f}"},
            na_rep="未记录",#na_rep="未记录"只改变显示，不会修改底层数据
        ),
        hide_index=True,
    )
st.subheader("订单与门店逐日对账")

try:
    order_files = sorted(SOURCE_DIR.glob("2026-*/订单报表/*订单创建日期.xlsx"))
    order_files = [p for p in order_files if not p.name.startswith("~$")]
    all_orders = load_orders(order_files)
    # 先对全部已加载数据做外连接，再筛选展示范围
    all_checks = reconcile_orders(daily,all_orders)
    # 找出筛选日期范围内的数据
    month_checks = all_checks.loc[
        all_checks["门店编号"].eq(store_id)
        & all_checks["日期"].dt.strftime("%Y-%m").eq(month)
    ]

    st.dataframe(
        month_checks["对账结果"]
        .value_counts()
        .rename_axis("对账结果")#给索引起名字
        .reset_index(name="天数"),#给计数列命名为“天数”，将索引变成普通列，新索引列值采用默认值0、1、2......
        hide_index=True,#隐藏左侧新生成的 0、1 行索引，网页上只展示“对账结果”和“天数”两列。
    )

    issues = month_checks.loc[
        ~month_checks["对账结果"].isin(["通过","零单一致"])
    ]

    if month_checks.empty:
        st.warning("所选期间没有对账记录。")
    elif not issues.empty:
        st.warning(f"有{len(issues)}条记录需要核验。")
        st.dataframe(issues,hide_index=True)
    else:
        st.success("所选期间的完结订单数与顾客实付对账无异常。")

except (ValueError,OSError) as error:
    st.error(f"对账模块不可用：{error}")


st.subheader("每日有效订单")
st.line_chart(selected, x="日期", y="有效订单")
st.subheader("每日平台报表收入")
st.line_chart(selected, x="日期", y="收入")
st.subheader("每日明细")
st.dataframe(
    selected[["日期", "有效订单", "营业额", "支出", "收入", "单均收入"]],
    hide_index=True,
)

st.subheader("月度经营余额")
balance_file = OUTPUT_DIR / "月度余额.csv"

if not balance_file.exists():
    st.warning("尚无月度余额结果。")
else:
    try:
        metadata_file = balance_file.with_suffix(".json")
        if not metadata_file.exists():
            raise ValueError("结果缺少签名，请重新运行main.py")
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        if (
                metadata["inputs"] != input_signature()
                or metadata["output_hash"] != file_hash(balance_file)
        ):
            raise ValueError("结果快照已失效，请重新运行main.py")
        balances = pd.read_csv(
            balance_file,
            dtype={"门店编号": "string", "月份": "string"},
        )
        if balances.duplicated(["门店编号", "月份"]).any():
            raise ValueError("月度余额存在重复门店月份")

        rows = balances.loc[
            balances["门店编号"].eq(str(store_id))
            & balances["月份"].eq(month)
        ]
        if rows.empty:
            st.warning("结果快照中没有所选门店月份。")
        else:
            row = rows.iloc[0]
            left, right = st.columns(2)
            before = row["月度扣食材包装后余额"]
            after = row["月度扣推广后余额"]
            left.metric(
                "扣食材包装后余额",
                f"{before:,.2f}元" if pd.notna(before) else "待核验",
            )
            right.metric(
                "扣推广后余额",
                f"{after:,.2f}元"
                if row["月度检查"] == "通过" and pd.notna(after)
                else "待核验",
            )
            if row["月度检查"] != "通过":
                st.warning(str(row["月度检查"]))
            st.caption(
                f"数据覆盖：{int(row['数据天数'])}/{int(row['当月应有天数'])}天；"
                f"推广已记录：{int(row['推广已记录天数'])}天。"
            )
        updated = datetime.fromtimestamp(balance_file.stat().st_mtime)
        st.caption(f"结果快照更新时间：{updated:%Y-%m-%d %H:%M:%S}")
        st.caption("标准成本估算；未扣房租、水电、人工等，不等于净利润。")
    except (OSError, ValueError, KeyError) as error:
        st.error(f"月度余额读取失败：{error}")

