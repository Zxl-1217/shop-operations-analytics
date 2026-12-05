import pandas as pd

def reconcile_orders(
        store_daily: pd.DataFrame,
        orders: pd.DataFrame,
)->pd.DataFrame:
    """比较门店日表与完结订单的每日笔数、实付金额。"""
    store = store_daily[
        ["门店编号", "日期", "有效订单", "顾客实付总额"]
    ].copy()
    store["顾客实付总额"] = pd.to_numeric(
        store["顾客实付总额"], errors="raise"
    )
    if store.isna().any().any():
        raise ValueError("门店对账字段存在空值")

    completed = orders.loc[orders["订单状态"] == "订单完结"]
    order_daily = (
        completed.groupby(["门店编号","下单日期"],as_index=False)
        .agg(
            完结订单数=("订单单号","size"),
            订单实付=("顾客实付","sum")
        )
        .rename(columns={"下单日期": "日期"})
    )

    check = store.merge(
        order_daily,
        on=["门店编号", "日期"],
        how="outer",#保留两侧全部日期，如果只有订单数据却没有门店日表，也能发现，而不会被左连接漏掉
        validate="one_to_one",
        indicator="匹配状态",
    )

    check["订单数差额"] = check["有效订单"] - check["完结订单数"]
    check["实付差额"] = (
        check["顾客实付总额"] - check["订单实付"]
    ).round(2)

    both = check["匹配状态"].eq("both")

    passed = (
        both
        & check["订单数差额"].eq(0)
        & check["实付差额"].abs().le(0.01)
    )
    # 表格.loc[行选择条件, 列名] = 新值
    check["对账结果"] = "单侧有数据，待核验"
    check.loc[both, "对账结果"] = "数值不一致"
    check.loc[passed, "对账结果"] = "通过"
    # “零单一致”表示：门店报表记录零单、零实付，订单侧没有完结记录，两者相符。
    zero_order_day = (
        check["匹配状态"].eq("left_only")
        & check["有效订单"].eq(0)
        & check["顾客实付总额"].eq(0)
    )
    check.loc[zero_order_day,"对账结果"] = "零单一致"

    return check.sort_values(["门店编号", "日期"]).reset_index(drop=True)