"""为美团、京东经营看板读取并统一门店日报字段。

本模块只负责网页展示所需的原始日报指标，不参与经营余额、订单成本或利润计算。
其中“平台报表收入”使用平台门店日报中的收入字段，仍未扣食材、包装、推广及期间费用。
"""

from pathlib import Path

import pandas as pd

from .config import SOURCE_DIR


MEITUAN_STORE_ID = "33128323"
JD_STORE_ID = "23429767"


def _normalise_dates(data: pd.DataFrame, column: str = "日期") -> pd.DataFrame:
    result = data.copy()
    result[column] = pd.to_datetime(result[column], errors="raise").dt.normalize()
    if result[column].isna().any():
        raise ValueError(f"{column}存在无法识别的日期")
    return result


def _numbers(
    data: pd.DataFrame,
    columns: list[str],
    label: str,
    nonnegative_columns: list[str] | None = None,
) -> pd.DataFrame:
    result = data.copy()
    nonnegative_columns = nonnegative_columns or []
    for column in columns:
        result[column] = pd.to_numeric(result[column], errors="raise")
        if result[column].isna().any():
            raise ValueError(f"{label}的{column}存在空值")
        if column in nonnegative_columns and result[column].lt(0).any():
            raise ValueError(f"{label}的{column}存在负数")
    return result


def _check_daily(data: pd.DataFrame, label: str) -> pd.DataFrame:
    result = data.sort_values("日期").reset_index(drop=True)
    if result.empty:
        raise ValueError(f"{label}没有数据")
    if result["日期"].duplicated().any():
        raise ValueError(f"{label}存在重复日期")
    return result


def load_meituan_dashboard_daily(
    source_dir: Path = SOURCE_DIR, store_id: str = MEITUAN_STORE_ID
) -> pd.DataFrame:
    """读取美团按天门店日报并转换为看板通用字段。

    返回字段：日期、有效订单、平台报表收入、曝光人数、进店人数、下单人数、
    新客曝光人数、新客进店人数、新客下单人数、老客曝光人数、老客进店人数、
    老客下单人数、来源文件。

    美团日报中的“营业收入”作为平台报表收入；推广费用由余额核对结果另行关联，
    避免把推广费用重复扣除或误当成平台报表收入。
    """
    files = sorted((source_dir).glob("2026-*/门店报表/美团外卖/*按天.csv"))
    if not files:
        raise ValueError("没有找到美团按天门店报表")

    required = [
        "日期", "门店id", "营业收入", "有效订单", "曝光人数", "入店人数", "下单人数",
        "曝光新客", "入店新客", "下单新客", "曝光老客", "入店老客", "下单老客",
    ]
    frames = []
    for path in files:
        try:
            data = pd.read_csv(
                path,
                encoding="utf-8-sig",
                dtype={"门店id": "string", "日期": "string"},
            )
        except UnicodeDecodeError:
            data = pd.read_csv(
                path,
                encoding="gb18030",
                dtype={"门店id": "string", "日期": "string"},
            )
        missing = set(required) - set(data.columns)
        if missing:
            raise ValueError(f"{path.name}缺少看板字段：{sorted(missing)}")
        data = data.loc[data["门店id"].astype("string").str.strip().eq(store_id), required].copy()
        if data.empty:
            continue
        data = _normalise_dates(data)
        # 用户已确认这些日期歇业且无收入、无有效订单；平台日报在部分版本中将两列留空。
        # 流量字段仍保留原始值，避免把展示口径误改成“无流量”。
        confirmed_zero_dates = pd.to_datetime(
            ["2026-06-21", "2026-09-25", "2026-09-26"]
        )
        closed = data["日期"].isin(confirmed_zero_dates)
        data.loc[closed, ["营业收入", "有效订单"]] = data.loc[
            closed, ["营业收入", "有效订单"]
        ].fillna(0)
        data = _numbers(
            data,
            [
                "营业收入", "有效订单", "曝光人数", "入店人数", "下单人数", "曝光新客",
                "入店新客", "下单新客", "曝光老客", "入店老客", "下单老客",
            ],
            path.name,
            nonnegative_columns=[
                "有效订单", "曝光人数", "入店人数", "下单人数", "曝光新客", "入店新客",
                "下单新客", "曝光老客", "入店老客", "下单老客",
            ],
        )
        data["来源文件"] = path.name
        frames.append(data)

    if not frames:
        raise ValueError(f"没有找到美团门店{store_id}的数据")
    data = pd.concat(frames, ignore_index=True)
    if data["日期"].duplicated().any():
        raise ValueError("美团看板日报存在重复日期，请检查是否重复下载")
    return _check_daily(
        data.rename(
            columns={
                "营业收入": "平台报表收入",
                "入店人数": "进店人数",
                "曝光新客": "新客曝光人数",
                "入店新客": "新客进店人数",
                "下单新客": "新客下单人数",
                "曝光老客": "老客曝光人数",
                "入店老客": "老客进店人数",
                "下单老客": "老客下单人数",
            }
        )[
            [
                "日期", "有效订单", "平台报表收入", "曝光人数", "进店人数", "下单人数",
                "新客曝光人数", "新客进店人数", "新客下单人数", "老客曝光人数",
                "老客进店人数", "老客下单人数", "来源文件",
            ]
        ],
        "美团看板日报",
    )


def load_jd_dashboard_daily(
    source_dir: Path = SOURCE_DIR, store_id: str = JD_STORE_ID
) -> pd.DataFrame:
    """读取京东按天门店日报并转换为看板通用字段。

    京东日报没有独立的“下单人数”字段，本看板使用“有效订单”作为下单量代理，
    并在页面上明确说明。京东日报也没有新客/老客分层字段，页面会提示暂不可用。
    """
    files = sorted((source_dir).glob("2026-*/门店报表/京东外卖/*.xlsx"))
    files = [path for path in files if not path.name.startswith("~$")]
    if not files:
        raise ValueError("没有找到京东门店日报")

    required = ["门店id", "日期", "收入", "有效订单", "曝光人数", "入店人数"]
    frames = []
    for path in files:
        data = pd.read_excel(path, sheet_name="数据", dtype={"门店id": "string"})
        missing = set(required) - set(data.columns)
        if missing:
            raise ValueError(f"{path.name}缺少看板字段：{sorted(missing)}")
        data = data.loc[data["门店id"].astype("string").str.strip().eq(store_id), required].copy()
        if data.empty:
            continue
        data = _normalise_dates(data)
        data = _numbers(
            data,
            ["收入", "有效订单", "曝光人数", "入店人数"],
            path.name,
            nonnegative_columns=["有效订单", "曝光人数", "入店人数"],
        )
        data["来源文件"] = path.name
        frames.append(data)

    if not frames:
        raise ValueError(f"没有找到京东门店{store_id}的数据")
    data = pd.concat(frames, ignore_index=True)
    if data["日期"].duplicated().any():
        raise ValueError("京东看板日报存在重复日期，请检查是否重复下载")
    data["下单人数"] = data["有效订单"]
    return _check_daily(
        data.rename(columns={"收入": "平台报表收入", "入店人数": "进店人数"})[
            ["日期", "有效订单", "平台报表收入", "曝光人数", "进店人数", "下单人数", "来源文件"]
        ],
        "京东看板日报",
    )


def attach_promotion_cost(
    dashboard_daily: pd.DataFrame,
    balance_daily: pd.DataFrame,
    balance_cost_column: str,
) -> pd.DataFrame:
    """把已核对的每日推广费用关联到看板日报，不改变余额核对表。"""
    if balance_cost_column not in balance_daily.columns:
        raise ValueError(f"余额日表缺少推广字段：{balance_cost_column}")
    costs = balance_daily[["日期", balance_cost_column]].copy()
    costs = costs.rename(columns={balance_cost_column: "推广费用"})
    result = dashboard_daily.merge(costs, on="日期", how="left", validate="one_to_one")
    return result.sort_values("日期").reset_index(drop=True)

