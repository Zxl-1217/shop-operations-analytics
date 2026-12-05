"""单独运行美团收入核对，不覆盖淘宝结果快照。"""

from shop_analytics.config import SOURCE_DIR, SUPPLEMENT_FILE, PROJECT_DIR
from shop_analytics.meituan import build_meituan_daily_income


if __name__ == "__main__":
    files = sorted(SOURCE_DIR.glob("*/门店报表/美团外卖/*按天.csv"))
    daily = build_meituan_daily_income(
        files, SUPPLEMENT_FILE, PROJECT_DIR / "美团外卖推广充值记录.xlsx"
    )
    print(f"美团每日收入核对：{len(daily)}天")
    print(daily["收入检查"].value_counts().to_string())
    columns = ["日期", "报表原始收入", "报表其它支出", "主账户充值加回金额", "点金推广计入费用", "扣推广后收入", "收入问题"]
    print("\n有主账户充值的日期（前5条）：")
    print(daily.loc[daily["主账户充值加回金额"].gt(0), columns].head().to_string(index=False))
    print("\n待核验日期：")
    print(daily.loc[daily["收入检查"].eq("待核验"), columns].to_string(index=False))
    historical = daily.loc[daily["日期"].between("2026-06-01", "2026-06-22")]
    print("\n6月1至22日推广口径：")
    print(historical[["日期", "经营状态", "点金推广实际消耗", "点金推广计入费用", "推广费用依据"]].to_string(index=False))
    print(f"该期间计入推广费用合计：{historical['点金推广计入费用'].sum():.2f}元")
    print("\n充值口径：6月23日前按支付宝，不推算金额、不加回；6月23日起无记录按没有充值。")
