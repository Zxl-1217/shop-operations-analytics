"""9月源数据初检：独立核对各来源，不因推广异常掩盖其他检查。"""
from pathlib import Path
from decimal import Decimal as D
import pandas as pd

from shop_analytics.store import load_store_daily
from shop_analytics.orders import load_orders
from shop_analytics.reconciliation import reconcile_orders
from check_meituan_settlement import normalize_transactions
from check_meituan_balance import markdown_table
from check_same_store_expenses import normalize_expenses
from shop_analytics.jd import decimal_amount

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "源数据报表/2026-09"


def count_check(daily, orders, date_column):
    """daily为日表DataFrame，必需字段日期、有效订单；每日期只能一行。
    orders为待比较的有效订单DataFrame，必需date_column指定的日期列；
    调用方负责状态筛选，本方法不把无完成时间自动视作取消。
    date_column为字符串列名。返回日期、有效订单、候选有效订单数、差额四列。
    日期须已转Timestamp。使用外连接保留订单单侧日期；无订单日候选数为0，
    日报缺失不填0。差额=候选数-日报有效订单，仅作对账不改原始日期。
    """
    if daily["日期"].isna().any() or daily["日期"].duplicated().any():
        raise ValueError("日报日期缺失或重复")
    if orders[date_column].isna().any():
        raise ValueError("候选有效订单日期缺失")
    counts = orders.groupby(date_column).size().rename("候选有效订单数")
    result = daily[["日期", "有效订单"]].merge(counts, left_on="日期", right_index=True,
                                                   how="outer", validate="one_to_one")
    result["候选有效订单数"] = result["候选有效订单数"].fillna(0).astype(int)
    result["差额"] = result["候选有效订单数"]-pd.to_numeric(result["有效订单"], errors="raise")
    return result.sort_values("日期")


def main():
    """无参数。读取9月源文件及当前补充资料，写独立Markdown初检报告。
    不刷新正式经营快照、不改Excel、不自动去重或假定未确认的成本规则。
    逐模块记录失败原因，失败模块不会获得通过结论；返回报告文件绝对路径。
    """
    lines = ["# 2026年9月三平台源数据初检", "",
             "本报告不是最终余额。重复推广不累加；无完成时间不自动认定取消；不改写原始数据。"]

    def show(title, frame):
        lines.extend(["", "## " + title, "", *markdown_table(frame)])
        print(title)
        print(frame.to_string(index=False))

    def coverage(platform, dates):
        expected = set(pd.date_range("2026-09-01", "2026-09-30"))
        actual = set(dates)
        lines.append(f"{platform}日报：{len(dates)}行，{len(actual)}个日期；缺日：{sorted(expected-actual)}；范围外：{sorted(actual-expected)}。")

    # 保留Excel实际行号，重复记录交由用户确认，不自动选择新旧版本。
    promo = pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="每日推广费用", header=3,
                          dtype={"门店编码": "string"})
    promo["Excel行号"] = range(5, len(promo)+5)
    promo = promo.dropna(subset=["日期", "门店编码", "推广工具或项目"], how="all")
    promo["日期"] = pd.to_datetime(promo["日期"], errors="raise").dt.normalize()
    keys = ["日期", "门店编码", "推广工具或项目"]
    duplicates = promo.loc[promo.duplicated(keys, keep=False)]
    show("推广重复记录（全部月份）", duplicates[["Excel行号", *keys, "实际消耗金额", "备注"]])
    p9 = promo.loc[promo["日期"].between("2026-09-01", "2026-09-30")]
    show("9月推广覆盖（记录数不是有效天数，重复尚未处理）",
         p9.groupby(["门店编码", "推广工具或项目"], as_index=False).agg(记录数=("日期", "size"), 日期数=("日期", "nunique")))
    expenses = normalize_expenses(pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="期间费用", header=3,
                                               dtype={"门店编码": "string"}))
    show("当前期间费用（历史月份也重新读取）", expenses[["月份", "费用项目", "金额", "备注", "费用记录检查", "金额口径"]])

    try:
        daily = load_store_daily(sorted(SOURCE.glob("门店报表/*按天.xlsx")))
        orders = load_orders(sorted(SOURCE.glob("订单报表/*订单创建日期.xlsx")))
        coverage("淘宝", daily["日期"])
        checked = reconcile_orders(daily, orders)
        show("淘宝对账状态", checked["对账结果"].value_counts().rename_axis("状态").reset_index(name="天数"))
        show("淘宝待核验日期", checked.loc[~checked["对账结果"].isin(["通过", "零单一致"])])
        show("淘宝订单状态", orders["订单状态"].value_counts().rename_axis("状态").reset_index(name="订单数"))
    except (ValueError, KeyError) as exc:
        lines.append("淘宝模块未完成：" + str(exc))
        print(lines[-1])

    try:
        daily = pd.concat([pd.read_csv(p, encoding="gb18030", dtype={"门店id": str})
                           for p in sorted(SOURCE.glob("门店报表/美团外卖/*按天.csv"))], ignore_index=True)
        orders = pd.concat([pd.read_csv(p, encoding="gb18030", dtype={"订单编号": str, "门店id": str})
                            for p in sorted(SOURCE.glob("订单报表/美团外卖/*.csv"))], ignore_index=True)
        if not daily["门店id"].eq("33128323").all() or not orders["门店id"].eq("33128323").all():
            raise ValueError("美团门店不符")
        if orders["订单编号"].isna().any() or orders["订单编号"].duplicated().any():
            raise ValueError("美团订单号缺失或重复")
        for data in [daily, orders]:
            data["日期"] = pd.to_datetime(data["日期"].astype(str), format="%Y%m%d")
        coverage("美团", daily["日期"])
        completed = orders.loc[orders["订单状态"].eq("已完成")].copy()
        checked = count_check(daily, completed, "日期")
        show("美团订单状态", orders["订单状态"].value_counts().rename_axis("状态").reset_index(name="订单数"))
        show("美团按报表日期订单数差异", checked.loc[checked["差额"].ne(0)])
        frames = []
        for path in sorted(SOURCE.glob("门店订单明细/*.xlsx")):
            if path.name.startswith("~$"):
                continue
            frame = pd.read_excel(path, sheet_name="订单明细", dtype=str)
            frame["来源文件"], frame["来源行"] = path.name, range(2, len(frame)+2)
            frames.append(frame)
        ledger = normalize_transactions(pd.concat(frames, ignore_index=True))
        summed = ledger.groupby("账单日期")["商家应收款"].sum().rename("账单交易净额")
        billcheck = daily[["日期", "营业收入"]].merge(summed, left_on="日期", right_index=True,
                                                      how="outer", validate="one_to_one")
        billcheck["营业收入"] = billcheck["营业收入"].map(decimal_amount)
        billcheck["账单交易净额"] = billcheck["账单交易净额"].fillna(D(0))
        billcheck["差额"] = billcheck["账单交易净额"]-billcheck["营业收入"]
        bad = billcheck.loc[billcheck["差额"].isna() | billcheck["差额"].abs().gt(D("0.01"))]
        lines.append(f"美团9月流水{len(ledger)}笔；逐日金额异常{len(bad)}天。")
        show("美团账单与日报金额差异", bad)
        primary = ledger.loc[ledger["交易类型"].eq("外卖订单")]
        show("美团已完成订单缺9月主账单", completed.loc[~completed["订单编号"].isin(primary["订单编号"]), ["订单编号", "日期", "完成时间"]])
        show("美团主账单不在9月已完成订单中", primary.loc[~primary["订单编号"].isin(completed["订单编号"]), ["订单编号", "账单日期", "商家应收款"]])
        recharge = ledger.loc[ledger["交易类型"].eq("推广账户充值")]
        show("美团账单主账户充值", recharge[["账单日期", "交易描述", "商家应收款"]])
        recorded = pd.read_excel(ROOT / "美团外卖推广充值记录.xlsx")
        recorded["充值日期"] = pd.to_datetime(recorded["充值日期"], errors="raise").dt.normalize()
        recorded = recorded.loc[recorded["充值日期"].between("2026-09-01", "2026-09-30") & recorded["充值方式"].eq("外卖主账户余额")].copy()
        recorded["充值金额"] = recorded["充值金额"].map(decimal_amount)
        if recorded["充值金额"].isna().any():
            raise ValueError("充值金额无效")
        a = recorded.groupby("充值日期")["充值金额"].sum().rename("记录主账户充值")
        b = (-recharge.groupby("账单日期")["商家应收款"].sum()).rename("账单主账户充值")
        recharge_check = pd.concat([a, b], axis=1).fillna(D(0))
        recharge_check["差额"] = recharge_check["记录主账户充值"]-recharge_check["账单主账户充值"]
        recharge_check.index.name = "日期"
        show("美团主账户充值逐日核对", recharge_check.reset_index())
        show("美团9月流水分类", ledger.groupby("交易类型", as_index=False).agg(笔数=("商家应收款", "size"), 净额=("商家应收款", "sum")))
    except (ValueError, KeyError) as exc:
        lines.append("美团模块未完成：" + str(exc))
        print(lines[-1])

    try:
        frames = {}
        for kind in ["订单报表", "门店报表"]:
            frames[kind] = pd.concat([pd.read_excel(p, sheet_name="数据", dtype={"订单编号": str, "门店id": str})
                                      for p in sorted(SOURCE.glob(f"{kind}/京东外卖/*.xlsx"))], ignore_index=True)
            if not frames[kind]["门店id"].eq("23429767").all():
                raise ValueError("京东门店不符")
            frames[kind]["日期"] = pd.to_datetime(frames[kind]["日期"], errors="raise").dt.normalize()
        daily, orders = frames["门店报表"], frames["订单报表"]
        if orders["订单编号"].isna().any() or orders["订单编号"].duplicated().any():
            raise ValueError("京东订单号缺失或重复")
        coverage("京东", daily["日期"])
        completed = orders.loc[orders["完成时间"].notna()]
        checked = count_check(daily, completed, "日期")
        lines.append(f"京东下载{len(orders)}笔，有完成时间{len(completed)}笔。")
        show("京东有完成时间订单与日报数量差异", checked.loc[checked["差额"].ne(0)])
        show("京东无完成时间订单（待确认）", orders.loc[orders["完成时间"].isna(), ["日期", "订单编号", "商品信息", "顾客实付", "是否商责取消"]])
        finished_dates = pd.to_datetime(completed["完成时间"], errors="raise").dt.normalize()
        cross_day = completed.loc[completed["日期"].ne(finished_dates), ["订单编号", "日期", "下单时间", "完成时间"]]
        show("京东跨日完成订单（不自动更改经营归属）", cross_day)
        lines.append("京东9月套餐及别名成本规则需确认是否沿用6至8月版本；当前成本脚本明确限制旧确认期间，不能为了出余额直接放宽。")
        valid = daily[["营业额", "支出", "收入"]].notna().all(axis=1) & (daily["营业额"]-daily["支出"]-daily["收入"]).abs().le(.011)
        show("京东日报收入恒等式异常", daily.loc[~valid, ["日期", "营业额", "支出", "收入"]])
    except (ValueError, KeyError) as exc:
        lines.append("京东模块未完成：" + str(exc))
        print(lines[-1])
    path = ROOT / "学习输出/9月三平台数据初检.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(path)
    return path


if __name__ == "__main__":
    main()
