"""已确认本人付款、无补贴退款、未出餐的自刷订单资金核对。"""

from decimal import Decimal as D

import pandas as pd

from .jd import decimal_amount
from .meituan_exclusions import CONFIRMED_SELF_ORDERS


def reconcile_self_orders(transactions):
    """transactions：每笔账单交易一行的DataFrame，全部必需字段：
    订单编号(str)、账单日期(Timestamp)、交易类型(str)、商家应收款、
    用户线上支付金额、用户线下支付金额、佣金(实付)、配送服务费(含补贴)。
    金额为带符号Decimal或数值文本。其他字段忽略，限已核验美团33128323账单。
    返回每日一行：日期、自刷订单数、自刷本人实付、自刷订单应收、自刷关联净额、
    自刷直接费用。本人实付仅取外卖订单主行；关联净额包括保险等独立流水。
    实际净费用=本人实付-关联净额，不再另扣已嵌在应收中的佣金。
    """
    linked = transactions.loc[transactions["订单编号"].isin(CONFIRMED_SELF_ORDERS)].copy()
    primary = linked.loc[linked["交易类型"].eq("外卖订单")]
    if len(primary) != 3 or set(primary["订单编号"]) != CONFIRMED_SELF_ORDERS:
        raise ValueError("自刷三笔主账单缺失或重复")
    if linked["账单日期"].isna().any():
        raise ValueError("自刷账单日期缺失")
    rows = []
    for _, row in primary.iterrows():
        fields = ["用户线上支付金额", "用户线下支付金额", "商家应收款", "佣金(实付)", "配送服务费(含补贴)"]
        values = [decimal_amount(row[col]) for col in fields]
        if any(v is None for v in values) or min(values[:2]) < 0:
            raise ValueError("自刷金额缺失或异常")
        paid = values[0]+values[1]
        if paid-values[2] != -values[3]-values[4]:
            raise ValueError("自付款与应收费用不符，不能按无补贴退款口径自动处理")
        group = linked.loc[linked["订单编号"].eq(row["订单编号"])]
        if not group["账单日期"].eq(row["账单日期"]).all():
            raise ValueError("自刷跨日附加交易需单独核对")
        amounts = group["商家应收款"].map(decimal_amount)
        if amounts.isna().any():
            raise ValueError("自刷关联金额缺失")
        net = sum(amounts, D(0))
        rows.append({"日期": row["账单日期"], "自刷订单数": 1, "自刷本人实付": paid,
                     "自刷订单应收": values[2], "自刷关联净额": net, "自刷直接费用": paid-net})
    return pd.DataFrame(rows).groupby("日期", as_index=False).sum()


def apply_self_adjustments(daily, adjustments):
    """daily为build_daily_balances日表，使用日期、有效订单、充值还原后收入、
    余额下限、余额上限；其他字段保留。adjustments为reconcile_self_orders返回
    全部六个金额/计数字段及日期。返回日表新增上述调整列、真实有效订单、
    经营调整后收入，余额上下限减本人实付。原收入及平台有效订单不覆盖。
    只应应用一次；食材包装需已由成本排除规则排除三笔未出餐订单。
    """
    if "自刷本人实付" in daily or daily["日期"].duplicated().any() or adjustments["日期"].duplicated().any():
        raise ValueError("重复调整或日期重复")
    if not set(adjustments["日期"]).issubset(set(daily["日期"])):
        raise ValueError("自刷日期不在日表范围")
    result = daily.merge(adjustments, on="日期", how="left", validate="one_to_one")
    for col in adjustments.columns.drop("日期"):
        result[col] = result[col].map(lambda v: D(0) if pd.isna(v) else v)
    result["自刷订单数"] = result["自刷订单数"].astype(int)
    result["真实有效订单"] = result["有效订单"]-result["自刷订单数"]
    if result["真实有效订单"].lt(0).any():
        raise ValueError("自刷订单数超过平台订单数")
    for source, target in [("充值还原后收入", "经营调整后收入"), ("余额下限", "余额下限"), ("余额上限", "余额上限")]:
        result[target] = [None if decimal_amount(v) is None else decimal_amount(v)-p
                          for v, p in zip(result[source], result["自刷本人实付"])]
    return result
