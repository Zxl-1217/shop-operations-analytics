import numpy as np
import pandas as pd

def read_product_costs(path) -> pd.DataFrame:
    """读取成本资料，保留套餐食材成本空值及原始日期。"""
    costs = pd.read_excel(
        path, sheet_name="商品成本",header=3,
        dtype={"自定义商品编码": "string"},
    ).dropna(how="all")

    required = [
        "自定义商品编码", "商品或耗材名称",
        "食材单位成本", "包装耗材单位成本",
        "成本生效日期", "成本结束日期",
    ]
    missing = set(required) - set(costs.columns)
    if missing:
        raise ValueError(f"成本表缺少字段：{sorted(missing)}")

    code = costs["自定义商品编码"].str.strip()
    if code.isna().any() or code.eq("").any():
        raise ValueError("成本表存在空商品编码")

    costs["自定义商品编码"] = code

    if code.duplicated().any():
        raise ValueError("同一编码存在多条成本，请先核验历史版本")

    for column in ["食材单位成本", "包装耗材单位成本"]:
        costs[column] = pd.to_numeric(costs[column], errors="raise")
        values = costs[column].dropna()
        if values.lt(0).any() or not np.isfinite(values).all():
            raise ValueError(f"{column}存在负数或非有限数值")
    return costs

# 给普通商品明细关联单位成本，暂不计算金额。
def attach_product_costs(items, costs) -> pd.DataFrame:
    """按商品编码关联候选成本，尚未核验成本有效期。"""
    columns = [
        "自定义商品编码", "商品或耗材名称", "成本计费单位",
        "食材单位成本", "包装耗材单位成本",
        "成本生效日期", "成本结束日期",
    ]
    # 用自定义商品编码关联，不再使用商品名称
    result = items.merge(
        costs[columns],
        how="left",
        on="自定义商品编码",
        validate="many_to_one",
        indicator="成本匹配状态",
    )

    if len(result) != len(items):
        raise ValueError("成本关联前后商品明细行数不一致")

    amounts_missing = result[
        ["食材单位成本", "包装耗材单位成本"]
    ].isna().any(axis=1)

    result["成本资料检查"] = "单位成本齐全"
    result.loc[amounts_missing, "成本资料检查"] = "待核验：单位成本缺失"
    result.loc[
        result["成本匹配状态"] == "left_only", "成本资料检查"
    ] = "待核验：商品编码未匹配"

    return result

# 计算普通商品明细的食材成本和包装成本。这次仍不计算套餐，也不汇总利润
"""
食材成本＝购买数量 × 食材单位成本
包装成本＝购买数量 × 包装耗材单位成本
"""
def calculate_regular_costs(data: pd.DataFrame) -> pd.DataFrame:
    """计算普通商品标准成本，异常记录保留空值。"""
    result = data.copy()
    dates = {}
    for column in ["下单日期", "成本生效日期", "成本结束日期"]:
        values = result[column].astype("string").str.strip()
        # format="mixed"表示运行这一列出现不同日期格式，逐个推断解析
        #errors="raise"表示非空内容无法解析为日期时，直接报错
        #.dt.normalize()将时、分、秒等时间部分归零
        dates[column] = pd.to_datetime(
            values.replace("", pd.NA), format="mixed", errors="raise"
        ).dt.normalize()

    ordered = dates["下单日期"]
    start = dates["成本生效日期"]
    end = dates["成本结束日期"]
    quantity = pd.to_numeric(result["数量"], errors="raise")

    checks = pd.DataFrame({
        "普通商品": result["是否套餐"].eq("否"),
        "名称有效": result["名称有效期检查"].eq("通过"),
        "资料齐全": result["成本资料检查"].eq("单位成本齐全"),
        "单位正确": result["成本计费单位"].eq("每份商品"),
        "数量正确": (
                np.isfinite(quantity) & quantity.gt(0) & quantity.mod(1).eq(0)#mod(1)表示除以1的余数
        ),
        "生效日期有效": ordered.notna() & start.notna() & ordered.ge(start),
        "结束日期有效": (
                end.isna() | (end.ge(start) & ordered.lt(end))
        ),
    }, index=result.index).fillna(False).astype(bool)#.fillna(False)实现把无法确定的检查结果也按“未通过”处理
    """.astype(bool)能保证所有列统一为普通 bool 类型"""

    passed = checks.all(axis=1)
    result["成本计算检查"] = "待核验"
    result.loc[passed, "成本计算检查"] = "通过"
    # 成本问题记录没有通过的检查名称
    """
    1、lambda row: ...：定义临时函数，等价于：
    def get_problems(row):
        return "；”.join(row.index[~row])
    2、axis=1表示每次取一行交给函数处理
    3、row 是一个 Series，row.index 是这一行 Series 的索引，也就是原表的列名：
    """
    result["成本问题"] = checks.apply(
        lambda row: "；".join(f"{name}未通过" for name in row.index[~row]), axis=1
    )

    for unit_column, output_column in [
        ("食材单位成本", "商品食材成本"),
        ("包装耗材单位成本", "商品包装成本"),
    ]:
        result[output_column] = np.nan
        result.loc[passed, output_column] = (
                quantity.loc[passed] * result.loc[passed, unit_column]
        )
    return result


"""
计算套餐组件的食材成本
组件食材成本＝组件实际数量 × 食材单位成本
注意：“组件实际数量”已经乘过套餐购买份数
"""
def calculate_component_food_costs(data: pd.DataFrame) -> pd.DataFrame:
    """计算已列出的组件食材成本，不代表套餐完整成本。"""
    result = data.copy()
    dates = {}
    for column in ["下单日期","成本生效日期","成本结束日期"]:
        values = result[column].astype("string").str.strip()
        dates[column] = pd.to_datetime(
            values.replace("", pd.NA), format="mixed", errors="raise"
        ).dt.normalize()

    ordered = dates["下单日期"]
    start = dates["成本生效日期"]
    end = dates["成本结束日期"]
    quantity = pd.to_numeric(result["组件实际数量"], errors="raise")
    food = pd.to_numeric(result["食材单位成本"], errors="raise")

    checks = pd.DataFrame({
        "组件非套餐": result["是否套餐"].eq("否"),
        "名称有效": result["名称有效期检查"].eq("通过"),
        "成本已匹配": result["成本匹配状态"].eq("both"),
        "食材成本有效": np.isfinite(food) & food.ge(0),
        "计费单位正确": result["成本计费单位"].eq("每份商品"),
        "数量正确": (
                np.isfinite(quantity) & quantity.gt(0) & quantity.mod(1).eq(0)
        ),
        "生效日期有效": ordered.notna() & start.notna() & ordered.ge(start),
        "结束日期有效": end.isna() | (end.ge(start) & ordered.lt(end)),
    }, index=result.index).fillna(False).astype(bool)

    passed = checks.all(axis=1)
    result["组件食材成本检查"] = "待核验"
    result.loc[passed, "组件食材成本检查"] = "通过"
    result["组件成本问题"] = checks.apply(
        lambda row: "；".join(row.index[~row]), axis=1
    )
    result["组件食材成本"] = np.nan
    result.loc[passed, "组件食材成本"] = (
            quantity.loc[passed] * food.loc[passed]
    )
    return result
"""
把组件汇总回套餐层，得到一行一个套餐条目的食材成本
已列组件食材小计：用于排查，可能只是部分组件的金额。
套餐食材成本：只有结构检查、组件检查及金额完整性都通过才填写，否则为空。
"""
def summarize_package_food_costs(components, structure) -> pd.DataFrame:
    """按套餐条目汇总，通过现有检查后才输出食材成本。"""
    keys = ["门店编号", "订单单号", "条目序号"]
    if components.duplicated(keys + ["组件序号"]).any():
        raise ValueError("存在重复组件，不能汇总")

    data = components.copy()
    data["组件通过"] = data["组件食材成本检查"].eq("通过")
    grouped = data.groupby(keys, as_index=False).agg(
        组件行数=("组件序号", "size"),
        通过行数=("组件通过", "sum"),
        有成本行数=("组件食材成本", "count"),
        已列组件食材小计=(
            "组件食材成本", lambda s: s.sum(min_count=1)
        ),
    )

    result = structure.merge(
        grouped, on=keys, how="outer",
        validate="one_to_one", indicator="组件汇总匹配",
    )
    if result["组件汇总匹配"].eq("right_only").any():
        raise ValueError("存在没有对应套餐结构记录的组件")

    passed = (
        result["组件汇总匹配"].eq("both")
        & result["结构初检"].eq("通过")
        & result["组件行数"].gt(0)
        & result["通过行数"].eq(result["组件行数"])
        & result["有成本行数"].eq(result["组件行数"])
    )
    result["套餐食材汇总检查"] = "待核验"
    result.loc[passed, "套餐食材汇总检查"] = "通过"
    result["套餐食材成本"] = result["已列组件食材小计"].where(passed)
    return result

"""
计算套餐基础包装成本
两种单人餐：主食＋小串
双人餐：两份主食
基础包装成本＝套餐购买数量 × 套餐包装耗材单位成本。 小吃、饮料的额外包装稍后另算。
"""
def calculate_package_base_packaging(data) -> pd.DataFrame:
    """计算已确认的三种套餐基础包装，不含额外组件包装。"""
    result = data.copy()
    known = [
        "（单人餐）招牌鳗鱼饭+小串+小吃+饮料",
        "（单人餐）招牌猪排饭+小串+小吃+饮料",
        "【超值自选】双人餐",
    ]
    dates = {}
    for column in ["下单日期", "成本生效日期", "成本结束日期"]:
        values = result[column].astype("string").str.strip()
        dates[column] = pd.to_datetime(
            values.replace("", pd.NA), format="mixed", errors="raise"
        ).dt.normalize()
    ordered, start, end = (
        dates["下单日期"], dates["成本生效日期"], dates["成本结束日期"]
    )
    quantity = pd.to_numeric(result["数量"], errors="raise")
    unit = pd.to_numeric(result["包装耗材单位成本"], errors="raise")

    checks = pd.DataFrame({
        "套餐类型正确": result["是否套餐"].eq("是"),
        "包装范围已确认": result["名称匹配键"].isin(known),
        "名称有效": result["名称有效期检查"].eq("通过"),
        "成本已匹配": result["成本匹配状态"].eq("both"),
        "单位正确": result["成本计费单位"].eq("每份商品"),
        "包装成本有效": np.isfinite(unit) & unit.ge(0),
        "数量正确": (
            np.isfinite(quantity) & quantity.gt(0) & quantity.mod(1).eq(0)
        ),
        "生效日期有效": ordered.notna() & start.notna() & ordered.ge(start),
        "结束日期有效": end.isna() | (end.ge(start) & ordered.lt(end)),
    }, index=result.index).fillna(False).astype(bool)

    passed = checks.all(axis=1)
    result["基础包装检查"] = "待核验"
    result.loc[passed, "基础包装检查"] = "通过"
    result["基础包装问题"] = checks.apply(
        lambda row: "；".join(row.index[~row]), axis=1
    )
    result["套餐基础包装成本"] = (quantity * unit).where(passed)
    return result

"""计算套餐组件的额外包装成本：单人餐只加小吃、饮料包装；双人餐只加自选小吃包装"""
def calculate_extra_packaging(components, structure) -> pd.DataFrame:
    """按套餐类型和组件分组，计算基础包装之外的费用。"""
    keys = ["门店编号", "订单单号", "条目序号"]
    result = components.merge(
        structure[keys + ["套餐名称", "结构初检"]],
        on=keys, how="left", validate="many_to_one",
    )
    single = result["套餐名称"].isin([
        "（单人餐）招牌鳗鱼饭+小串+小吃+饮料",
        "（单人餐）招牌猪排饭+小串+小吃+饮料",
    ])
    double = result["套餐名称"].eq("【超值自选】双人餐")
    group = result["组件分组"]
    covered = (
        (single & group.eq("主食+小串"))
        | (double & group.eq("自选主食2份"))
    )
    extra = (
        (single & group.isin(["小吃", "饮料-常温冰镇请备注"]))
        | (double & group.eq("自选小吃"))
    )
    quantity = pd.to_numeric(result["组件实际数量"], errors="raise")
    unit = pd.to_numeric(result["包装耗材单位成本"], errors="raise")
    common = (
        result["结构初检"].eq("通过")
        & result["组件食材成本检查"].eq("通过")
    )
    passed = (
        common & (covered | (extra & np.isfinite(unit) & unit.ge(0)))
    ).fillna(False).astype(bool)

    result["包装处理方式"] = "待核验：未识别范围"
    result.loc[covered, "包装处理方式"] = "基础包装已覆盖"
    result.loc[extra, "包装处理方式"] = "需另计包装"
    result["额外包装检查"] = "待核验"
    result.loc[passed, "额外包装检查"] = "通过"
    result["组件额外包装成本"] = np.nan
    result.loc[passed & covered, "组件额外包装成本"] = 0.0
    result.loc[passed & extra, "组件额外包装成本"] = (
        quantity.loc[passed & extra] * unit.loc[passed & extra]
    )
    return result
"""
套餐包装成本＝基础包装成本＋组件额外包装成本
套餐食材包装合计＝套餐食材成本＋套餐包装成本
"""
def combine_package_costs(base, food, components) -> pd.DataFrame:
    """合并套餐食材和包装成本，拒绝遗漏或重复记录。"""
    keys = ["门店编号", "订单单号", "条目序号"]
    if components.duplicated(keys + ["组件序号"]).any():
        raise ValueError("额外包装存在重复组件")
    for table in [base, food, components]:
        if table[keys].isna().any().any():
            raise ValueError("套餐定位字段存在空值")
    base_keys = pd.MultiIndex.from_frame(base[keys])
    for table in [food, components]:
        other = pd.MultiIndex.from_frame(table[keys])
        if len(base_keys.difference(other)) or len(other.difference(base_keys)):
            raise ValueError("食材、基础包装、组件的套餐范围不一致")

    data = components.assign(
        包装通过=components["额外包装检查"].eq("通过").fillna(False)
    )
    extra = data.groupby(keys, as_index=False).agg(
        包装组件行数=("组件序号", "size"),
        包装通过行数=("包装通过", "sum"),
        包装有值行数=("组件额外包装成本", "count"),
        额外包装小计=("组件额外包装成本", lambda s: s.sum(min_count=1)),
    )
    result = base.merge(
        food[keys + ["组件行数", "套餐食材成本", "套餐食材汇总检查"]],
        on=keys, how="left", validate="one_to_one",
    ).merge(extra, on=keys, how="left", validate="one_to_one")

    passed = (
        result["基础包装检查"].eq("通过")
        & result["套餐食材汇总检查"].eq("通过")
        & result["包装组件行数"].eq(result["组件行数"])
        & result["包装通过行数"].eq(result["包装组件行数"])
        & result["包装有值行数"].eq(result["包装组件行数"])
        & result[["套餐基础包装成本", "套餐食材成本"]].notna().all(axis=1)
    ).fillna(False)
    result["套餐成本检查"] = "待核验"
    result.loc[passed, "套餐成本检查"] = "通过"
    result["商品食材成本"] = result["套餐食材成本"].where(passed)
    result["商品包装成本"] = (
        result["套餐基础包装成本"] + result["额外包装小计"]
    ).where(passed)
    result["食材包装成本合计"] = result["商品食材成本"] + result["商品包装成本"]
    return result



"""
把套餐与普通商品成本合并
"""
def combine_item_costs(items, regular, packages) -> pd.DataFrame:
    """将两类成本关联回原商品条目，核验遗漏、重复和计算状态。"""
    keys = ["门店编号", "订单单号", "条目序号"]
    amounts = ["商品食材成本", "商品包装成本"]

    regular_part = regular[
        keys + amounts + ["成本计算检查"]
    ].rename(columns={"成本计算检查": "原成本检查"}).assign(成本来源="普通商品")
    #assign() 是 pandas DataFrame 的方法，用来新增列或替换已有列，并返回一个新的 DataFrame
    package_part = packages[
        keys + amounts + ["套餐成本检查"]
    ].rename(columns={"套餐成本检查": "原成本检查"}).assign(成本来源="套餐")

    combined = pd.concat([regular_part, package_part], ignore_index=True)
    for table in [items, combined]:
        if table[keys].isna().any().any():
            raise ValueError("商品定位字段存在空值")
        if table.duplicated(keys).any():
            raise ValueError("商品条目重复，不能合并成本")

    result = items.merge(
        combined, on=keys, how="outer",
        validate="one_to_one", indicator="商品成本匹配",
    )
    if not result["商品成本匹配"].eq("both").all():
        raise ValueError("商品明细与成本记录范围不一致，请检查遗漏或多余条目")

    expected_source = result["是否套餐"].map({"否": "普通商品", "是": "套餐"})
    valid_amounts = (
        np.isfinite(result[amounts]) & result[amounts].ge(0)
    ).all(axis=1)
    passed = (
        result["原成本检查"].eq("通过")
        & result["成本来源"].eq(expected_source)
        & valid_amounts
    ).fillna(False)

    result["商品成本检查"] = "待核验"
    result.loc[passed, "商品成本检查"] = "通过"
    result.loc[~passed, amounts] = np.nan
    result["食材包装成本合计"] = (
        result["商品食材成本"] + result["商品包装成本"]
    )
    return result

"""
订单汇总函数
同一订单可能有多个商品，所以按“门店编号＋订单单号”分组，不再把条目序号放入分组字段
"""
def summarize_order_costs(orders, items) -> pd.DataFrame:
    """汇总完结订单成本，不允许把部分成本当作完整成本。"""
    keys = ["门店编号", "订单单号"]
    completed = orders.loc[
        orders["订单状态"].eq("订单完结"),
        keys + ["下单日期", "商品数"],
    ].copy()
    for table in [completed, items]:
        if table[keys].isna().any().any():
            raise ValueError("订单定位字段存在空值")
    if completed.duplicated(keys).any():
        raise ValueError("完结订单重复")
    if items.duplicated(keys + ["条目序号"]).any():
        raise ValueError("商品条目重复")

    data = items.copy()
    data["条目通过"] = (
        data["商品成本检查"].eq("通过")
        & data[["商品食材成本", "商品包装成本"]].notna().all(axis=1)
    ).fillna(False)
    grouped = data.groupby(keys, as_index=False).agg(
        商品条目数=("条目序号", "size"),
        已通过条目数=("条目通过", "sum"),
        明细商品数量=("数量", "sum"),
        已列食材小计=("商品食材成本", lambda s: s.sum(min_count=1)),
        已列包装小计=("商品包装成本", lambda s: s.sum(min_count=1)),
    )
    result = completed.merge(
        grouped, on=keys, how="outer",
        validate="one_to_one", indicator="订单成本匹配",
    )
    if result["订单成本匹配"].eq("right_only").any():
        raise ValueError("成本明细包含不属于完结订单的记录")

    expected_qty = pd.to_numeric(result["商品数"], errors="raise")
    passed = (
        result["订单成本匹配"].eq("both")
        & result["商品条目数"].gt(0)
        & result["已通过条目数"].eq(result["商品条目数"])
        & result["明细商品数量"].eq(expected_qty)
    ).fillna(False)
    result["订单成本检查"] = "待核验"
    result.loc[passed, "订单成本检查"] = "通过"
    result["订单食材成本"] = result["已列食材小计"].where(passed)
    result["订单包装成本"] = result["已列包装小计"].where(passed)
    result["订单食材包装成本"] = result["订单食材成本"] + result["订单包装成本"]
    return result

"""
把订单成本汇总成每日成本，与门店日表关联
日期没有订单时，只有已对账确认的“零单一致”才能填0；其他缺失继续待核验。
store_daily：合并后的门店日报表
            来源：load_store_daily(report_files) 的返回结果
            每行含义：一家门店某一天的经营数据
orders：完结订单成本汇总表
            来源：summarize_order_costs(all_orders, item_costs) 的返回结果
            每行含义：一笔完结订单及其食材、包装成本
reconciliation：订单与门店逐日对账表
            来源：reconcile_orders(combined, all_orders) 的返回结果
            每行含义：一家门店某一天，门店日报与订单汇总的对比结果
"""
def build_daily_costs(store_daily, orders, reconciliation) -> pd.DataFrame:
    """关联每日成本，仅对已核验的零订单日填0。"""
    keys = ["门店编号", "日期"]
    if orders[["门店编号", "下单日期"]].isna().any().any():
        raise ValueError("订单门店或日期缺失")
    if orders.duplicated(["门店编号", "订单单号"]).any():
        raise ValueError("订单成本存在重复订单")

    data = orders.copy()
    data["成本通过"] = (
        data["订单成本检查"].eq("通过")
        & data[["订单食材成本", "订单包装成本"]].notna().all(axis=1)
    ).fillna(False)
    grouped = data.groupby(["门店编号", "下单日期"], as_index=False).agg(
        成本订单数=("订单单号", "size"),
        成本通过订单数=("成本通过", "sum"),
        已列食材成本=("订单食材成本", lambda s: s.sum(min_count=1)),
        已列包装成本=("订单包装成本", lambda s: s.sum(min_count=1)),
    ).rename(columns={"下单日期": "日期"})

    result = store_daily.merge(
        grouped, on=keys, how="outer",
        validate="one_to_one", indicator="每日成本匹配",
    ).merge(
        reconciliation[keys + ["对账结果"]],
        on=keys, how="left", validate="one_to_one",
    )
    passed = (
        result["每日成本匹配"].eq("both")
        & result["对账结果"].eq("通过")
        & result["成本订单数"].eq(result["有效订单"])
        & result["成本通过订单数"].eq(result["成本订单数"])
    ).fillna(False)
    zero = (
        result["每日成本匹配"].eq("left_only")
        & result["对账结果"].eq("零单一致")
        & result["有效订单"].eq(0)
    ).fillna(False)

    result["每日成本检查"] = "待核验"
    result.loc[passed, "每日成本检查"] = "通过"
    result.loc[zero, "每日成本检查"] = "零单一致"
    for source, target in [
        ("已列食材成本", "每日食材成本"),
        ("已列包装成本", "每日包装成本"),
    ]:
        result[target] = result[source].where(passed)
        result.loc[zero, target] = 0.0
    result["每日食材包装成本"] = result["每日食材成本"] + result["每日包装成本"]
    return result.sort_values(keys).reset_index(drop=True)

"""
加入推广费用，计算两项余额
扣食材包装后余额＝平台报表收入－食材成本－包装成本
扣推广后余额＝扣食材包装后余额－推广费用
两者都不是净利润，尚未扣除房租、水电、人工等，也未包含未建模的损耗

daily：一家门店一天的收入和成本
        来源：从 daily_costs 选列
        全部字段：门店编号、日期、收入、每日食材成本、每日包装成本、每日成本检查
promotion：一家门店一天的推广消耗合计
        来源：从已有 promotion 选列
        全部字段：门店编号、日期、推广费用
"""
def calculate_daily_balance(daily, promotion) -> pd.DataFrame:
    """计算标准成本口径余额，不是净利润。
    daily：门店编号、日期、收入、每日食材成本、每日包装成本、
           每日成本检查；一家门店一天一行。
    promotion：门店编号、日期、推广费用；一家门店一天一行。
    推广未记录时，扣推广后余额留空。
    """
    keys = ["门店编号", "日期"]
    for table in [daily, promotion]:
        if table[keys].isna().any().any():
            raise ValueError("门店编号或日期存在空值")
    result = daily.merge(
        promotion, on=keys, how="left",
        validate="one_to_one", indicator="推广匹配状态",
    )
    amounts = ["收入", "每日食材成本", "每日包装成本", "推广费用"]
    for column in amounts:
        result[column] = pd.to_numeric(result[column], errors="raise")

    cost_ok = (
        result["每日成本检查"].isin(["通过", "零单一致"])
        & np.isfinite(result[amounts[:3]]).all(axis=1)
        & result[["每日食材成本", "每日包装成本"]].ge(0).all(axis=1)
    ).fillna(False)
    fee_ok = (
        result["推广匹配状态"].eq("both")
        & np.isfinite(result["推广费用"])
        & result["推广费用"].ge(0)
    ).fillna(False)

    result["扣食材包装后余额"] = (
        result["收入"] - result["每日食材成本"] - result["每日包装成本"]
    ).where(cost_ok)
    result["扣推广后余额"] = (
        result["扣食材包装后余额"] - result["推广费用"]
    ).where(cost_ok & fee_ok)
    result["余额检查"] = "待核验：收入或成本"
    result.loc[cost_ok & ~fee_ok, "余额检查"] = "待核验：推广缺失或无效"
    result.loc[cost_ok & fee_ok, "余额检查"] = "通过"
    return result

"""
月度余额汇总
重点：不能让sum()跳过空值后把不完整的余额显示成整月余额

daily：每行代表一家门店的一天
        来源：从 daily_balance 选取
"""
def summarize_monthly_balance(daily: pd.DataFrame) -> pd.DataFrame:
    """输入门店每日余额精简表；缺日期或缺余额时不输出整月余额。"""
    data = daily.copy()
    data["日期"] = pd.to_datetime(data["日期"], errors="raise").dt.normalize()
    keys = ["门店编号", "日期"]
    if data[keys].isna().any().any() or data.duplicated(keys).any():
        raise ValueError("门店日期缺失或重复，不能汇总月度余额")

    data["月份"] = data["日期"].dt.strftime("%Y-%m")
    data["当月应有天数"] = data["日期"].dt.days_in_month
    data["日检查通过"] = data["余额检查"].eq("通过").fillna(False)
    result = data.groupby(["门店编号", "月份"], as_index=False).agg(
        数据天数=("日期", "nunique"),
        当月应有天数=("当月应有天数", "first"),
        推广已记录天数=("推广费用", "count"),
        扣推广前有效天数=("扣食材包装后余额", "count"),
        扣推广后有效天数=("扣推广后余额", "count"),
        日检查通过天数=("日检查通过", "sum"),
        已记录推广费用=("推广费用", lambda s: s.sum(min_count=1)),
        月度扣食材包装后余额=(
            "扣食材包装后余额", lambda s: s.sum(min_count=1)
        ),
        月度扣推广后余额=("扣推广后余额", lambda s: s.sum(min_count=1)),
    )

    full_month = result["数据天数"].eq(result["当月应有天数"])
    before_ok = full_month & result["扣推广前有效天数"].eq(result["数据天数"])
    after_ok = (
        before_ok
        & result["扣推广后有效天数"].eq(result["数据天数"])
        & result["日检查通过天数"].eq(result["数据天数"])
    )
    result["月度扣食材包装后余额"] = (
        result["月度扣食材包装后余额"].where(before_ok)
    )
    result["月度扣推广后余额"] = result["月度扣推广后余额"].where(after_ok)
    result["月度检查"] = "待核验：日期或每日数据不完整"
    result.loc[after_ok, "月度检查"] = "通过"
    return result

