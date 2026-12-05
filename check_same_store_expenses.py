"""同店余额扣除已记录共同期间费用；不推断未记录费用为零。"""

from decimal import Decimal

import pandas as pd

from check_same_store_balance import STORES, main as calculate_balances, calculation_signature
from inspect_jd_reports import table
from shop_analytics.config import PROJECT_DIR, SUPPLEMENT_FILE
from shop_analytics.jd import decimal_amount

BASE_ITEMS = ("店面租金", "员工工资", "水电费")


def normalize_expenses(expenses):
    """expenses为补充资料期间费用工作表DataFrame，每行一项月度费用。

    全部输入字段：所属月份、门店编码、费用项目、金额、分摊说明、备注。
    所属月份须填当月1日；编码属于已确认同一实体店的三个平台之一。
    当前三项费用为整店总额，平台编码仅作归属标记，不复制成三份。

    返回保留原6字段，新增月份(str YYYY-MM)、计入金额(Decimal或None)、
    费用记录检查、费用记录问题、金额口径；所属月份转Timestamp，文本去除首尾空白。
    金额口径仅对用户确认的2026年6至8月每月484元水电费标记平均分摊，其他记录不猜测。
    同店同月同项目重复（即使填写不同平台编码）直接报错，避免重复扣减。
    非三项基础费用、金额异常或分摊说明不明保留待核验，不自动计作零。
    """
    columns = ["所属月份", "门店编码", "费用项目", "金额", "分摊说明", "备注"]
    missing = set(columns) - set(expenses.columns)
    if missing:
        raise ValueError(f"期间费用缺少字段：{sorted(missing)}")
    data = expenses[columns].dropna(how="all").copy()
    data["所属月份"] = pd.to_datetime(data["所属月份"], errors="raise")
    if data["所属月份"].isna().any() or not data["所属月份"].dt.day.eq(1).all() or not data["所属月份"].eq(data["所属月份"].dt.normalize()).all():
        raise ValueError("所属月份须为当月1日且不含时间")
    for column in ["门店编码", "费用项目", "分摊说明"]:
        data[column] = data[column].astype("string").str.strip()
    if not data["门店编码"].isin(STORES.values()).all():
        raise ValueError("期间费用门店编码缺失或不属于已确认同店范围")
    if data["费用项目"].isna().any() or data["费用项目"].eq("").any():
        raise ValueError("费用项目为空")
    data["月份"] = data["所属月份"].dt.strftime("%Y-%m")
    if data.duplicated(["月份", "费用项目"]).any():
        raise ValueError("同店同月费用项目重复，需确认是否重复录入或分笔账单")
    rows = []
    for _, row in data.iterrows():
        amount = decimal_amount(row["金额"])
        problems = []
        if amount is None or amount < 0:
            problems.append("金额缺失或无效；负数须核验退款或冲销")
        if row["费用项目"] not in BASE_ITEMS:
            problems.append("新增费用项目需确认是否与成本或推广重复")
        if pd.isna(row["分摊说明"]) or row["分摊说明"] != "这些费用是整店总额":
            problems.append("整店总额归属说明需核验")
        allocated = (row["费用项目"] == "水电费" and row["月份"] in ["2026-06", "2026-07", "2026-08"]
                     and amount == Decimal("484"))
        rows.append({**row.to_dict(), "计入金额": amount if not problems else None,
                     "费用记录检查": "通过" if not problems else "待核验", "费用记录问题": "；".join(problems),
                     "金额口径": "用户确认：平均分摊金额，非当月实际账单" if allocated else "按源表记录，金额口径未单独确认"})
    return pd.DataFrame(rows, columns=columns + ["月份", "计入金额", "费用记录检查", "费用记录问题", "金额口径"])


def deduct_recorded_expenses(balances, expenses):
    """balances为同店月表，每月一行，来自summarize_same_store，全部字段：
      月份、可汇总平台数、推广估算天数、同店余额下限、同店余额上限、汇总检查、问题说明。
    expenses为normalize_expenses返回表，每月每项费用一行，全部字段见该函数说明。

    返回保留balances全部字段，并新增：已记录费用项目数、店面租金、员工工资、
      水电费、已记录期间费用合计、费用检查、费用问题、扣已记录费用后余额下限、
      扣已记录费用后余额上限、结果检查。
    只汇总balances已有月份；范围之外费用保留在明细，不分摊进其他月份。
    基础三项缺任一项或待核验则不输出费用后余额；明确0元合法，空值不算0元。
    通过仅表示这三项记录可用于计算，不保证税费、损耗、老板工资等所有费用齐全。
    """
    if balances.empty or balances["月份"].isna().any() or balances["月份"].duplicated().any():
        raise ValueError("同店月表为空或月份缺失、重复")
    if expenses.duplicated(["月份", "费用项目"]).any():
        raise ValueError("同月费用重复")
    rows = []
    for _, balance in balances.iterrows():
        group = expenses.loc[expenses["月份"].eq(balance["月份"])]
        missing = [name for name in BASE_ITEMS if name not in set(group["费用项目"])]
        problems = [f"缺少记录：{'、'.join(missing)}"] if missing else []
        if not group["费用记录检查"].eq("通过").all():
            problems.append("费用记录存在待核验项")
        amounts = [decimal_amount(value) for value in group["计入金额"]]
        amounts_valid = all(value is not None and value >= 0 for value in amounts)
        if not amounts_valid:
            problems.append("计入金额不完整或无效")
        total = sum(amounts, Decimal(0)) if len(group) and amounts_valid else None
        lower, upper = decimal_amount(balance["同店余额下限"]), decimal_amount(balance["同店余额上限"])
        balance_valid = (balance["汇总检查"] in ["通过", "通过（含推广估算）"] and balance["可汇总平台数"] == 3
                         and lower is not None and upper is not None and lower <= upper)
        valid = balance_valid and not problems and total is not None
        row = {**balance.to_dict(), "已记录费用项目数": len(group)}
        indexed = group.set_index("费用项目")
        row.update({name: indexed.loc[name, "计入金额"] if name in indexed.index else None for name in BASE_ITEMS})
        row.update({"已记录期间费用合计": total, "费用检查": "基础三项记录可用" if not problems else "待核验",
                    "费用问题": "；".join(problems), "扣已记录费用后余额下限": lower - total if valid else None,
                    "扣已记录费用后余额上限": upper - total if valid else None,
                    "结果检查": "可计算（仅扣已记录费用）" if valid else "待核验，不出最终余额"})
        rows.append(row)
    return pd.DataFrame(rows)


def load_expense_results():
    """无参数；实时读取并返回(平台月表, 费用明细表, 扣费后月表)，不写文件。

    三表完整字段分别见normalize_months、normalize_expenses和deduct_recorded_expenses。
    计算前后检查输入指纹，防止刷新期间读到不一致版本。
    """
    before = calculation_signature()
    platforms, balances = calculate_balances(write_report=False)
    raw = pd.read_excel(SUPPLEMENT_FILE, sheet_name="期间费用", header=3, dtype={"门店编码": "string"})
    expenses = normalize_expenses(raw)
    results = deduct_recorded_expenses(balances, expenses)
    if before != calculation_signature():
        raise ValueError("计算期间数据或代码发生变化，请重新计算")
    return platforms, expenses, results


def main():
    _, expenses, results = load_expense_results()
    columns = ["月份", "同店余额下限", "同店余额上限", *BASE_ITEMS, "已记录期间费用合计", "扣已记录费用后余额下限", "扣已记录费用后余额上限", "结果检查"]
    lines = ["# 同店已记录期间费用扣除核对", "", "数据来源：补充资料.xlsx → 期间费用（第4行表头）。金额单位：元。", "",
             "表内费用注明为整店总额，虽挂在淘宝门店编码下，仍从三平台同店余额中每月仅扣一次，不按平台复制扣除。",
             "按所属月份计入，未按营业天数或订单数分摊；不改变源表金额，不重复扣食材、包装或推广。",
             "这里只扣已记录店面租金、员工工资、水电费；未核实所有税费、损耗、折旧或老板劳动成本，不直接称为净利润。",
             "水电费按用户更正后的当前源表读取：6月484元，7至9月每月1000元。6月保留原平均分摊说明；更正月份不再沿用484元，不将费用记录自动解释为逐月实际现金支出。",
             "费用合计列仅代表已记录部分；缺基础项目或同店余额不完整时，费用后余额保留空值。", "",
             "## 月度结果", "", table(results[columns]), "", "## 待核验事项", "",
             table(results.loc[results["结果检查"].ne("可计算（仅扣已记录费用）"), ["月份", "问题说明", "费用问题"]]), "",
             "## 期间费用原始记录与检查", "", table(expenses), "",
             "5月费用仅保留追溯，没有三平台同店余额，未计入其他月份；9月费用不扣入6至8月。网页同店页使用同一计算函数实时读取。"]
    path = PROJECT_DIR / "学习输出/同店期间费用扣除核对.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(results[columns].to_string(index=False))
    print(path)
    return results


if __name__ == "__main__":
    main()
