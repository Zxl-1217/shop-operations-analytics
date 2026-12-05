# from mailcap import subst
from pathlib import Path
import warnings

import pandas as pd


# 读取单个订单报表数据
def read_orders(file_path: Path) -> pd.DataFrame:
    """读取一份按订单创建日期导出的订单报表。"""
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="Workbook contains no default style, apply openpyxl's default",
            category=UserWarning,
            module=r"openpyxl\.styles\.stylesheet",
        )
        orders = pd.read_excel(
            file_path,
            sheet_name="data",
            dtype={"订单单号":"string","门店编号":"string"},
        )

    required = ["订单单号", "门店编号", "下单时间", "订单状态"]
    missing = set(required) - set(orders.columns)
    if missing:
        raise ValueError(f"{file_path.name}缺少字段：{sorted(missing)}")
    if orders.empty:
        raise ValueError(f"{file_path.name}没有订单记录")
    # 字段格式化设置
    for column in ["订单单号", "门店编号", "订单状态"]:
        orders[column] = orders[column].astype("string").str.strip()
        orders[column] = orders[column].replace("",pd.NA)

    orders["下单时间"] = pd.to_datetime(
        orders["下单时间"],errors="raise"
    )
    if orders[required].isna().any().any():
        raise ValueError(f"{file_path.name}关键字段存在空值")

    if orders.duplicated(["门店编号","订单单号"]).any():
        raise ValueError(f"{file_path.name}存在重复订单")
    # #.dt.normalize()将下单时间的时分秒归零，例如 2026-07-01 12:35:20 变为 2026-07-01 00:00:00
    orders["下单日期"] = orders["下单时间"].dt.normalize()
    orders["来源文件"] = file_path.name

    amount_columns = ["顾客实付", "商家成本", "平台补贴"]

    missing_amounts = set(amount_columns) - set(orders.columns)
    if missing_amounts:
        raise ValueError(f"订单缺少金额字段：{sorted(missing_amounts)}")

    for column in amount_columns:
        orders[column] = pd.to_numeric(
            orders[column],errors="raise"
        )

    if orders[amount_columns].isna().any().any():
        raise ValueError("订单金额存在空值，请检查原始报表")
    # 改名只作用于内存中的表，不修改原始Excel
    orders = orders.rename(
        columns={"商家成本":"商家活动成本"}
    )
    # 原导出字段保留作追溯，不用于业务计算
    if "活动总补贴" in orders.columns:
        orders = orders.rename(
            columns={"活动总补贴":"平台原始活动总补贴"}
        )

    orders["活动总补贴"] = (orders["商家活动成本"] + orders["平台补贴"]).round(2)

    return orders.sort_values("下单时间").reset_index(drop=True)

# 合并多个订单报表数据，前提是这些报表具有一样的列名
def load_orders(file_paths: list[Path]) -> pd.DataFrame:
    """读取多份订单报表，并检查跨文件重复订单。"""
    if not file_paths:
        raise ValueError("没有提供订单文件")

    frames = []
    for file_path in file_paths:
       orders = read_orders(file_path)
       frames.append(orders)
    # ignore_index=True重置索引列，丢弃旧的索引列
    combined = pd.concat(frames, ignore_index=True)
    # 按门店编号和订单单号去重，防止数据重复,把重复的行标记出来
    duplicate_mask = combined.duplicated(
        subset = ["门店编号","订单单号"],
        keep = False#如果存在多条重复记录，从上到下第一次出现的行为False
    )

    if duplicate_mask.any():
        details = combined.loc[
            duplicate_mask,#行选择条件，保留值为True的行
            ["门店编号", "订单单号", "订单状态", "来源文件"]#列选择条件
        ]
        raise ValueError(
            "不同文件之间存在重复订单：\n"
            +details.to_string(index=False)
        )
    return combined.sort_values(
        ["门店编号", "下单时间"]
    ).reset_index(drop=True)

