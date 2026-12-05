"""美团33128323成本统计排除口径；不覆盖原始订单及退款状态。"""

CONFIRMED_UNPREPARED = frozenset({
    "ID:2202150602709403597", "ID:2002151134234365787",
    "ID:2802156850228133495", "ID:3802168461267706401",
    "ID:4102193813925073935", "ID:2202207254026730952",
    "ID:2502259170315278753",
})

CONFIRMED_SELF_ORDERS = frozenset({
    "ID:2102265762039443393", "ID:2102277730000979793", "ID:2102278813609690683",
})


def exclusion_reasons(orders):
    """orders为已核验美团33128323的数据表，每行订单或商品条目。
    只读取订单编号、订单状态两列，其余字段不使用、不修改。
    返回与输入同索引的字符串Series：空字符串表示不排除，否则为排除依据。
    已取消订单按用户简化口径排除；七笔指定订单按未出餐全退确认排除。
    未知新订单即使有退款标记也不自动排除。
    """
    if orders[["订单编号", "订单状态"]].isna().any().any():
        raise ValueError("排除核验的订单编号或状态为空")
    reasons = orders["订单编号"].map(lambda _: "")
    reasons.loc[orders["订单状态"].eq("已取消")] = "用户口径：已取消订单不计成本"
    reasons.loc[orders["订单编号"].isin(CONFIRMED_UNPREPARED)] = "用户逐笔确认：未出餐、全额退款，不计成本"
    reasons.loc[orders["订单编号"].isin(CONFIRMED_SELF_ORDERS)] = "用户逐笔确认：本人付款自刷、未出餐，无食材包装成本"
    return reasons
