from pathlib import Path
from typing import List
from unittest import result

import pandas as pd
import warnings

from openpyxl.pivot import record


# 读取、校验和计算门店数据
# 读取单份门店报表日数据并返回
def read_store_daily(file_path: Path) -> pd.DataFrame:
    """读取并校验一份门店日表，返回清洗后的数据。"""

    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="Workbook contains no default style, apply openpyxl's default",
            category=UserWarning,
            module=r"openpyxl\.styles\.stylesheet"
        )
        daily = pd.read_excel(
            file_path,
            sheet_name="data",
            dtype={"门店编号": "string"}
        )


    required = ["日期", "门店编号", "有效订单", "营业额", "支出", "收入"]
    missing = set(required) - set(daily.columns)
    if missing:
        raise ValueError(f"{file_path.name}缺少字段：{sorted(missing)}")

    daily["日期"] = pd.to_datetime(daily["日期"], errors="raise")

    for column in [ "有效订单", "营业额", "支出", "收入"]:
        daily[column] = pd.to_numeric(daily[column], errors="raise")
    # 检查关键字段是否有空值的情况
    if daily[required].isna().any().any():
        raise ValueError(f"{file_path.name}存在关键字段空值")
    # 检查是否有重复行数据
    # duplicated是pandas中用来标记和查找重复行的函数，返回值是一个布尔值的序列
    if daily.duplicated(["门店编号","日期"]).any():
        raise ValueError(f"{file_path.name}存在重复的门店日期")

    # 检查收入是否对平
    difference = (daily["营业额"] - daily["支出"] - daily["收入"]).round(2)
    if difference.abs().gt(0.01).any():
        raise ValueError(f"{file_path.name}存在收入未对平的日期")

    daily["单均收入"] = daily["收入"].div(
        daily["有效订单"].where(daily["有效订单"] > 0)
    )

    daily["来源文件"] = file_path.name
    return daily.sort_values("日期").reset_index(drop=True)

    #读取文件夹下多分门店日报表数据 合并表格并返回
def load_store_daily(file_paths: List[Path]) -> pd.DataFrame:
    """读取多份门店日表，合并并检查跨文件重复。"""
    if not file_paths:
        raise ValueError("没有提供门店日表文件")

    frames = []

    for file_path in file_paths:
        daily = read_store_daily(file_path)
        frames.append(daily)
    # 按列名对其，把这些表上下拼接，并给拼接后的数据索引重新编号，避免每个月都从索引0开始
    combined = pd.concat(frames, ignore_index=True)
    duplicate_mask = combined.duplicated(
        subset=["门店编号","日期"],
        keep=False   #把重复组中的所有记录标出来，方便对照来源文件
    )
    # 取出所有重复行保存到details中
    if duplicate_mask.any():
        details = combined.loc[
            duplicate_mask,
            ["门店编号","日期","来源文件"]
        ]
        raise ValueError(
            "不同文件之间存在重复的门店日期：\n"
            +details.to_string(index=False)
        )
    return combined.sort_values(
        ["门店编号","日期"]
    ).reset_index(drop=True)
# 按门店和月份汇总报表经营指标
def summarize_store_monthly(daily: pd.DataFrame) -> pd.DataFrame:
    """按门店和月份汇总经营指标。"""
    data = daily.copy()

    # 提取年和月，例如2026-07-15 -> 2026-07
    data["月份"] = data["日期"].dt.to_period("M").astype(str)

    # 按门店编号和月份分组，as_index=False 让分组字段继续作为普通列保留
    # agg指定每组怎么计算
    monthly = (
        data.groupby(["门店编号","月份"], as_index=False)
        .agg(
            数据天数=("日期","nunique"),#统计不同日期的数量，不是营业天数，因为0订单日也可能有一行数据
            有效订单=("有效订单","sum"),
            营业额=("营业额","sum"),
            支出=("支出","sum"),
            收入=("收入","sum")#新表中的"收入"列取自原表"收入"列的合计
        )
    )
    monthly["单均收入"] = monthly["收入"].div(
        monthly["有效订单"].where(monthly["有效订单"] > 0)
    )

    return monthly.sort_values(
        ["门店编号","月份"]
    ).reset_index(drop=True)

"""汇总所选期间的日表流量，并计算转化率。"""
def summarize_store_traffic(daily: pd.DataFrame) -> dict:
    columns = ["曝光人数","进店人数","下单人数"]
    missing = set(columns) - set(daily.columns)
    if missing:
        raise ValueError(f"缺少流量字段：{sorted(missing)}")
    if daily.empty:
        raise ValueError("没有可用于流量分析的数据")

    traffic = daily[columns].copy()
    for column in columns:
        traffic[column] = pd.to_numeric(traffic[column],errors="raise")

    if traffic.isna().any().any():
        raise ValueError("流量字段存在空值")
    if traffic.lt(0).any().any():
        raise ValueError("流量人数不能为负数")

    totals = traffic.sum()
    exposure = totals["曝光人数"]
    visits = totals["进店人数"]
    buyers = totals["下单人数"]

    return {
        "曝光人数":exposure,
        "进店人数":visits,
        "下单人数":buyers,
        "进店转化率": visits / exposure if exposure > 0 else None,
        "下单转化率": buyers / visits if visits > 0 else None,
    }

"""分别汇总平台新客、老客的流量和转化率"""
def summarize_customer_traffic(daily: pd.DataFrame) -> pd.DataFrame:

    records = []

    for customer_type in ["新客","老客"]:
        # 将新客或老客字段映射为已有函数认识的字段名
        mapping = {
            f"{customer_type}曝光人数": "曝光人数",
            f"{customer_type}进店人数": "进店人数",
            f"{customer_type}下单人数": "下单人数",
        }

        missing = set(mapping) - set(daily.columns)

        if missing:
            raise ValueError(f"缺少客群字段：{sorted(missing)}")
        traffic_data = daily[list(mapping)].rename(columns=mapping)
        # 复用已有的数值校验、汇总和转化率计算
        result = summarize_store_traffic(traffic_data)
        result["客群"] = customer_type
        records.append(result)

    return pd.DataFrame(records)[
        ["客群","曝光人数","进店人数","下单人数","进店转化率","下单转化率"]
    ]


