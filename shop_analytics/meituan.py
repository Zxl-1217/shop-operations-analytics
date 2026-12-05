"""美团每日收入核对；独立于现有淘宝成本计算。"""

from pathlib import Path

import numpy as np
import pandas as pd


def _require(data, columns, label):
    missing = set(columns) - set(data.columns)
    if missing:
        raise ValueError(f"{label}缺少字段：{sorted(missing)}")
    if data[columns].isna().any().any():
        raise ValueError(f"{label}存在关键字段空值")


def _numbers(data, columns, label, nonnegative=False, allow_missing=False):
    for column in columns:
        data[column] = pd.to_numeric(data[column], errors="raise")
        values = data[column].dropna() if allow_missing else data[column]
        if not np.isfinite(values).all():
            raise ValueError(f"{label}的{column}存在空值或非有限数值")
        if nonnegative and data[column].lt(0).any():
            raise ValueError(f"{label}的{column}不能为负数")


def build_meituan_daily_income(
    store_files: list[Path], supplement_file: Path, recharge_file: Path
) -> pd.DataFrame:
    """读取三类文件，返回美团33128323每日收入核对表。

    参数
    ----
    store_files: 按天门店CSV路径列表，不是DataFrame；不能传按月汇总文件。
        每行一个门店日期，读取字段：日期、门店id、营业收入、其它支出、
        优惠前总额、补贴及支出、有效订单。其他原始列不参与本步骤。
    supplement_file: 补充资料Excel路径，读取“每日推广费用”，第4行表头。
        原表全部字段：日期、门店编码、推广工具或项目、实际消耗金额、备注。
        每行一个门店日期推广项目；只取33128323的点金推广，备注不参与计算。
    recharge_file: 充值记录Excel路径，读取第一张工作表，第1行表头。
        原表全部字段：充值日期、充值金额、充值方式、充值后余额。
        每行一笔美团充值，可同日多笔；充值后余额不参与计算。
        2026-06-23起无记录按没有充值处理；此前按用户确认的支付宝
        充值口径，不加回收入，历史充值金额未知，不推算充值金额。

    返回
    ----
    DataFrame，每行一个美团门店日期，全部字段依次为：
    平台、门店编号、日期、有效订单、报表原始收入、报表其它支出、
    主账户充值加回金额、充值还原后收入、点金推广实际消耗、
    推广匹配状态、扣推广后收入、收入检查、收入问题、来源文件、
    点金推广计入费用、推广费用依据、是否推广估算、经营状态、充值处理依据、
    收入处理依据。
    金额单位元；日期为Timestamp；门店编号为字符串。
    点金推广实际消耗保留源表值；点金推广计入费用才参与减法。
    2026年6月1至22日缺记录的营业日按30元估算，6月20、21日歇业按0。
    是否推广估算为bool；推广费用依据、经营状态、充值处理依据为说明文本。
    收入检查区分“通过”“按估算计算”“待核验”，估算不冒充实际记录。
    若日后补回真实消耗，优先采用真实记录；歇业日有消耗或订单则待核验。
    收入处理依据记录原报表或用户确认的零收支口径。仅33128323在
    2026-06-21、2026-09-25、2026-09-26允许报表空值按零参与计算，原始字段仍保留空值。
    当天若出现非零报表数值，与用户确认冲突，保持待核验而不覆盖。
    报表数值缺失、推广消耗缺失或加回金额超过其它支出时，扣推广后收入为空。
    这是尚未扣食材、包装、房租等费用的收入核对，不是利润。
    """
    if not store_files:
        raise ValueError("没有美团按天门店报表")
    required = ["日期", "门店id", "营业收入", "其它支出", "优惠前总额", "补贴及支出", "有效订单"]
    frames = []
    for path in store_files:
        if not path.name.endswith("按天.csv"):
            raise ValueError(f"只能读取美团按天CSV：{path.name}")
        try:
            data = pd.read_csv(path, encoding="utf-8-sig", dtype={"门店id": "string", "日期": "string"})
        except UnicodeDecodeError:
            data = pd.read_csv(path, encoding="gb18030", dtype={"门店id": "string", "日期": "string"})
        if set(required) - set(data.columns):
            raise ValueError(f"{path.name}缺少必要字段")
        _require(data, ["日期", "门店id"], path.name)
        data = data[required].copy()
        data["日期"] = pd.to_datetime(data["日期"], format="%Y%m%d", errors="raise")
        if not data["门店id"].eq("33128323").all():
            raise ValueError("美团门店编码不符")
        _numbers(data, required[2:], path.name, allow_missing=True)
        orders = data["有效订单"].dropna()
        if (orders.lt(0) | orders.mod(1).ne(0)).any():
            raise ValueError("有效订单必须是非负整数")
        if (data["优惠前总额"] - data["补贴及支出"] - data["营业收入"]).round(2).abs().gt(0.01).any():
            raise ValueError("美团报表原始收入未对平")
        data["来源文件"] = path.name
        frames.append(data)
    daily = pd.concat(frames, ignore_index=True).rename(columns={
        "门店id": "门店编号", "营业收入": "报表原始收入", "其它支出": "报表其它支出"
    })
    if daily.duplicated(["门店编号", "日期"]).any():
        raise ValueError("美团门店日表存在重复日期，请检查是否重复下载")

    report_columns = ["有效订单", "报表原始收入", "报表其它支出", "优惠前总额", "补贴及支出"]
    confirmed_zero = daily["门店编号"].eq("33128323") & daily["日期"].isin(pd.to_datetime(["2026-06-21", "2026-09-25", "2026-09-26"]))
    zero_conflict = confirmed_zero & daily[report_columns].fillna(0).ne(0).any(axis=1)
    zero_eligible = confirmed_zero & ~zero_conflict
    # 计算副本补零，源表字段保留原样，便于追溯人工确认。
    daily["收入处理依据"] = "按原始报表"
    daily.loc[zero_eligible, "收入处理依据"] = "用户确认歇业；报表无非零收支，空值按零计算"
    daily.loc[zero_conflict, "收入处理依据"] = "报表非零记录与用户确认的零收支口径冲突"
    income_for_calculation = daily["报表原始收入"].copy()
    income_for_calculation.loc[zero_eligible] = 0.0

    recharge = pd.read_excel(recharge_file).dropna(how="all")
    _require(recharge, ["充值日期", "充值金额", "充值方式"], "充值记录")
    recharge["充值日期"] = pd.to_datetime(recharge["充值日期"], errors="raise").dt.normalize()
    _numbers(recharge, ["充值金额"], "充值记录", nonnegative=True)
    if not recharge["充值方式"].isin(["外卖主账户余额", "支付宝", "微信支付", "微信扫码支付"]).all():
        raise ValueError("发现未知充值方式，请先确认是否从主账户扣款")
    addback = recharge.loc[recharge["充值方式"].eq("外卖主账户余额")].groupby("充值日期")["充值金额"].sum()
    daily["主账户充值加回金额"] = daily["日期"].map(addback).fillna(0)
    historical = daily["日期"].lt(pd.Timestamp("2026-06-23"))
    if (historical & daily["主账户充值加回金额"].gt(0)).any():
        raise ValueError("6月23日前主账户充值记录与支付宝历史口径冲突，请核实")
    daily["充值处理依据"] = "按充值记录；无记录按没有充值"
    daily.loc[historical, "充值处理依据"] = "用户确认按支付宝充值；金额未知；不加回收入"
    daily["充值还原后收入"] = income_for_calculation + daily["主账户充值加回金额"]

    promotion = pd.read_excel(supplement_file, sheet_name="每日推广费用", header=3, dtype={"门店编码": "string"}).dropna(how="all")
    _require(promotion, ["门店编码", "推广工具或项目"], "推广费用")
    promotion = promotion.loc[promotion["门店编码"].eq("33128323") & promotion["推广工具或项目"].eq("点金推广")].copy()
    _require(promotion, ["日期", "实际消耗金额"], "美团点金推广")
    promotion["日期"] = pd.to_datetime(promotion["日期"], errors="raise").dt.normalize()
    _numbers(promotion, ["实际消耗金额"], "美团点金推广", nonnegative=True)
    if promotion.duplicated("日期").any():
        raise ValueError("同一日期点金推广记录重复，请先核实，不能直接累加")
    daily = daily.merge(promotion[["日期", "实际消耗金额"]], on="日期", how="left", validate="one_to_one", indicator="推广匹配状态")
    daily = daily.rename(columns={"实际消耗金额": "点金推广实际消耗"})
    # 原始消耗与计算采用的费用分开，避免估算冒充实际记录。
    closed = daily["日期"].isin(pd.to_datetime(["2026-06-20", "2026-06-21", "2026-09-25", "2026-09-26"]))
    estimate_period = daily["日期"].between("2026-06-01", "2026-06-22")
    missing_actual = daily["点金推广实际消耗"].isna()
    estimated = estimate_period & ~closed & missing_actual
    daily["经营状态"] = np.where(closed, "用户确认歇业", "未标记歇业")
    daily["点金推广计入费用"] = daily["点金推广实际消耗"].copy()
    daily["推广费用依据"] = np.where(missing_actual, "缺少记录", "补充资料实际消耗")
    daily["是否推广估算"] = estimated
    daily.loc[estimated, "点金推广计入费用"] = 30.0
    daily.loc[estimated, "推广费用依据"] = "用户授权：2026年6月1至22日营业日按30元估算"
    daily.loc[closed & missing_actual, "点金推广计入费用"] = 0.0
    daily.loc[closed & missing_actual, "推广费用依据"] = "用户确认歇业，推广费用按0"
    daily["收入问题"] = ""
    conflict = closed & (daily["点金推广实际消耗"].gt(0) | daily["有效订单"].gt(0))
    daily.loc[conflict, "收入问题"] = "歇业口径与实际消耗或订单记录冲突；"
    # merge保持左表行顺序，按日期重新确定确认范围，避免依赖临时索引。
    confirmed_zero = daily["门店编号"].eq("33128323") & daily["日期"].isin(pd.to_datetime(["2026-06-21", "2026-09-25", "2026-09-26"]))
    zero_conflict = confirmed_zero & daily[report_columns].fillna(0).ne(0).any(axis=1)
    daily.loc[zero_conflict, "收入问题"] += "报表与用户确认的零收支口径冲突；"
    report_missing = daily[report_columns].isna().any(axis=1) & ~(confirmed_zero & ~zero_conflict)
    daily.loc[report_missing, "收入问题"] += "门店报表数值缺失；"
    missing = daily["点金推广计入费用"].isna()
    excessive = daily["主账户充值加回金额"].gt(0) & (daily["主账户充值加回金额"] - daily["报表其它支出"]).round(2).gt(0.01)
    daily.loc[missing, "收入问题"] += "点金推广消耗缺失；"
    daily.loc[excessive, "收入问题"] += "主账户充值超过报表其它支出，需核对扣款日期或口径；"
    daily["收入问题"] = daily["收入问题"].str.rstrip("；")
    valid = daily["收入问题"].eq("")
    daily["收入检查"] = np.where(valid, "通过", "待核验")
    daily.loc[valid & estimated, "收入检查"] = "按估算计算"
    daily["扣推广后收入"] = (daily["充值还原后收入"] - daily["点金推广计入费用"]).where(valid)
    daily["平台"] = "美团外卖"
    return daily[["平台", "门店编号", "日期", "有效订单", "报表原始收入", "报表其它支出", "主账户充值加回金额", "充值还原后收入", "点金推广实际消耗", "推广匹配状态", "扣推广后收入", "收入检查", "收入问题", "来源文件", "点金推广计入费用", "推广费用依据", "是否推广估算", "经营状态", "充值处理依据", "收入处理依据"]].sort_values("日期").reset_index(drop=True)
