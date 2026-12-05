"""京东收入及门店推广关联，不包含食材成本或期间费用。"""

from decimal import Decimal, InvalidOperation

import pandas as pd


def decimal_amount(value):
    """将有限数字转为Decimal；缺失、非数字、无穷大返回None，不当作零。"""
    if pd.isna(value):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def build_jd_daily_income(store_daily, promotion):
    """关联京东日报与指定推广工具，返回每日收入核对表。

    store_daily：京东门店日报DataFrame，每门店每天一行，传入全部字段为：
      门店id、日期、有效订单、营业额、支出、收入、来源文件。
      门店id为23429767，收入尚未扣门店推广费用。来源文件为相对项目路径。
    promotion：补充资料的每日推广费用DataFrame，每门店、日期、工具一行，
      传入全部字段为：日期、门店编码、推广工具或项目、实际消耗金额、备注。
      可以包含其他平台；仅使用23429767＋门店推广，不混入其他工具。

    返回保留store_daily全部字段，新增：门店推广费用、推广备注、推广匹配状态、
      扣推广后收入、收入检查、收入问题。日期规范为Timestamp，计算金额Decimal。
    不充值加回、不从顾客实付反推收入、不重复扣支出；零消耗是有效记录，
    缺失不填零。重复门店日期抛错。营业额-支出与收入允许一分钱舍入差。
    非日报范围的推广记录不计入本次汇总，避免仅有推广数据就补造收入日期。
    """
    data = store_daily.copy()
    if data.empty:
        raise ValueError("京东日报为空")
    if not data["门店id"].astype("string").str.strip().eq("23429767").fillna(False).all():
        raise ValueError("京东日报包含其他或缺失门店")
    data["日期"] = pd.to_datetime(data["日期"], errors="raise").dt.normalize()
    if data["日期"].isna().any() or data["日期"].duplicated().any():
        raise ValueError("京东日报日期缺失或重复")
    p = promotion.loc[
        promotion["门店编码"].astype("string").str.strip().eq("23429767")
        & promotion["推广工具或项目"].astype("string").str.strip().eq("门店推广")
    ].copy()
    p["日期"] = pd.to_datetime(p["日期"], errors="raise").dt.normalize()
    if p["日期"].isna().any() or p["日期"].duplicated().any():
        raise ValueError("京东门店推广日期缺失或重复")
    p = p[["日期", "实际消耗金额", "备注"]].rename(columns={"实际消耗金额": "门店推广费用", "备注": "推广备注"})
    data = data.merge(p, on="日期", how="left", validate="one_to_one", indicator="推广匹配状态")
    rows = []
    for _, row in data.iterrows():
        income, sales, expenses, promo = [decimal_amount(row[c]) for c in ["收入", "营业额", "支出", "门店推广费用"]]
        problems = []
        if income is None or sales is None or expenses is None:
            problems.append("日报金额缺失或无效")
        elif abs(sales - expenses - income) > Decimal("0.01"):
            problems.append("营业额减支出与收入不一致")
        count = decimal_amount(row["有效订单"])
        if count is None or count < 0 or count != count.to_integral_value():
            problems.append("有效订单数无效")
        if promo is None or promo < 0:
            problems.append("门店推广消耗缺失或无效")
        rows.append({**row.to_dict(), "门店推广费用": promo,
                     "扣推广后收入": income - promo if not problems else None,
                     "收入检查": "通过" if not problems else "待核验", "收入问题": "；".join(problems)})
    return pd.DataFrame(rows).sort_values("日期").reset_index(drop=True)
