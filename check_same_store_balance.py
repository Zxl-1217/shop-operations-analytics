"""三个平台同店月度余额汇总；完整月份才合计，不扣共同期间费用。"""

import json
from decimal import Decimal

import pandas as pd

from shop_analytics.config import PROJECT_DIR, SOURCE_DIR, SUPPLEMENT_FILE, OUTPUT_DIR
from shop_analytics.snapshots import input_signature, file_hash
from shop_analytics.jd import decimal_amount
from check_meituan_balance import main as calculate_meituan
from check_jd_balance import main as calculate_jd
from inspect_jd_reports import table

STORES = {"淘宝闪购": "1340420983", "美团外卖": "33128323", "京东外卖": "23429767"}
FIELDS = ["平台", "平台门店编号", "月份", "数据天数", "应有天数", "余额下限", "余额上限", "可汇总", "推广估算天数", "口径说明"]


def read_taobao():
    """无参数；校验main.py生成的CSV及签名后读取淘宝月表。

    返回每门店每月一行，全部字段：门店编号、月份、数据天数、当月应有天数、
    推广已记录天数、月度扣食材包装后余额、月度扣推广后余额、月度检查。
    失效快照抛错，不把旧数字或缺失数字当作当前结果。
    """
    path = OUTPUT_DIR / "月度余额.csv"
    metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    if metadata["inputs"] != input_signature() or metadata["output_hash"] != file_hash(path):
        raise ValueError("淘宝余额快照已失效，请先重新运行main.py")
    result = pd.read_csv(path, dtype={"门店编号": "string", "月份": "string"})
    if result["门店编号"].isna().any() or not result["门店编号"].eq(STORES["淘宝闪购"]).all():
        raise ValueError("淘宝月表包含未确认属于同店的门店")
    return result


def normalize_months(taobao, meituan, jd):
    """将三张平台月表转换成统一表，不在此求三平台之和。

    taobao：read_taobao返回表，全部字段见其说明；单值余额同时作为上下限。
    meituan：美团月表，每月一行，全部字段为月份、统计起日、统计止日、数据天数、
      当月天数、可计算天数、推广估算天数、纳入成本订单数、缺选菜套餐条目数、
      充值还原后收入、点金推广计入费用、成本下限、成本上限、余额下限、余额上限、月度状态。
    jd：京东月表，每月一行，全部字段为月份、数据天数、应有天数、通过天数、
      纳入成本订单数、区间条目数、收入、门店推广费用、成本下限、成本上限、
      余额下限、余额上限、月度检查。

    返回每平台每月一行，全部字段为FIELDS列出的10列。金额Decimal、四位小数，
    可汇总为bool。美团阶段金额保留供追溯，但明确不可合入完整自然月。
    门店身份：淘宝由CSV核验，美团/京东由各自源读取器核验，再绑定用户确认的同店关系。
    """
    rows = []
    def add(platform, row, days, lo, hi, valid, estimate, note):
        values = [decimal_amount(lo), decimal_amount(hi)]
        rows.append(dict(zip(FIELDS, [platform, STORES[platform], str(row["月份"]), int(row["数据天数"]), int(days),
                                     *(v.quantize(Decimal("0.0001")) if v is not None else None for v in values),
                                     bool(valid), int(estimate), note])))

    for _, row in taobao.iterrows():
        note = str(row["月度检查"])
        if row["推广已记录天数"] < row["当月应有天数"]:
            note += f"；推广仅记录{int(row['推广已记录天数'])}/{int(row['当月应有天数'])}天"
        add("淘宝闪购", row, row["当月应有天数"], row["月度扣推广后余额"], row["月度扣推广后余额"], row["月度检查"] == "通过", 0, note)
    for _, row in meituan.iterrows():
        period = pd.Period(row["月份"], freq="M")
        valid = (row["月度状态"] == "完整月份" and row["可计算天数"] == period.days_in_month
                 and pd.Timestamp(row["统计起日"]) == period.start_time
                 and pd.Timestamp(row["统计止日"]) == period.end_time.normalize())
        note = f"{row['月度状态']}；统计至{row['统计止日']:%Y-%m-%d}"
        if row["推广估算天数"]:
            note += f"；含{int(row['推广估算天数'])}天推广估算"
        add("美团外卖", row, row["当月天数"], row["余额下限"], row["余额上限"], valid, row["推广估算天数"], note)
    for _, row in jd.iterrows():
        add("京东外卖", row, row["应有天数"], row["余额下限"], row["余额上限"], row["月度检查"] == "通过" and row["通过天数"] == row["应有天数"], 0, str(row["月度检查"]))
    return pd.DataFrame(rows, columns=FIELDS)


def summarize_same_store(platform_months):
    """platform_months为normalize_months返回的统一DataFrame，每平台每月一行。

    全部输入字段：平台、平台门店编号、月份、数据天数、应有天数、余额下限、
      余额上限、可汇总、推广估算天数、口径说明。只接受STORES三个同店平台。
    返回每月一行，全部字段：月份、可汇总平台数、推广估算天数、同店余额下限、
      同店余额上限、汇总检查、问题说明。一个平台缺失/异常/非整月则合计为空。
    不重复扣推广，不扣房租等期间费用，不合计不同期间，不取中点。
    """
    data = platform_months.copy()
    if data.empty or data[["平台", "平台门店编号", "月份"]].isna().any().any():
        raise ValueError("平台月表为空或关键字段缺失")
    if data.duplicated(["平台", "月份"]).any():
        raise ValueError("同一平台月份重复，不能重复计入")
    for _, row in data.iterrows():
        if STORES.get(row["平台"]) != str(row["平台门店编号"]):
            raise ValueError("平台或门店不属于已确认同店范围")
        period = pd.Period(row["月份"], freq="M")
        if str(period) != row["月份"]:
            raise ValueError("月份须为YYYY-MM")
    records = []
    for period in pd.period_range(data["月份"].min(), data["月份"].max(), freq="M"):
        month = str(period)
        group = data.loc[data["月份"].eq(month)].set_index("平台")
        lower = upper = Decimal(0)
        count = 0
        problems = []
        for platform in STORES:
            if platform not in group.index:
                problems.append(f"{platform}缺少当月结果")
                continue
            row = group.loc[platform]
            lo, hi = decimal_amount(row["余额下限"]), decimal_amount(row["余额上限"])
            complete = row["数据天数"] == row["应有天数"] == pd.Period(month).days_in_month
            if pd.isna(row["可汇总"]) or row["可汇总"] != True or not complete or lo is None or hi is None or lo > hi:
                problems.append(f"{platform}：{row['口径说明']}（未满足完整有效月度汇总条件）")
            else:
                count += 1
                lower += lo
                upper += hi
        estimates = int(group["推广估算天数"].sum())
        records.append({"月份": month, "可汇总平台数": count, "推广估算天数": estimates,
                        "同店余额下限": lower if not problems else None,
                        "同店余额上限": upper if not problems else None,
                        "汇总检查": "待核验" if problems else ("通过（含推广估算）" if estimates else "通过"),
                        "问题说明": "；".join(problems)})
    return pd.DataFrame(records)


def calculation_signature():
    """无参数；记录本次各平台计算涉及的输入文件及Python代码指纹，防止计算期间改动。"""
    files = [p for p in SOURCE_DIR.rglob("*") if p.suffix.lower() in [".csv", ".xlsx"] and not p.name.startswith("~$")]
    files += [SUPPLEMENT_FILE, PROJECT_DIR / "美团外卖推广充值记录.xlsx", PROJECT_DIR / "学习输出/美团商品名称确认结果.xlsx", PROJECT_DIR / "outputs/meituan_bounds/costs.json", OUTPUT_DIR / "月度余额.csv", OUTPUT_DIR / "月度余额.json"]
    files += list(PROJECT_DIR.glob("*.py")) + list((PROJECT_DIR / "shop_analytics").rglob("*.py"))
    return {p.relative_to(PROJECT_DIR).as_posix(): file_hash(p) for p in sorted(set(files))}


def main(write_report=True):
    """write_report布尔参数：True生成同店核对报告，False只返回(平台月表, 同店月表)。"""
    before = calculation_signature()
    taobao = read_taobao()
    _, meituan = calculate_meituan(write_report=False)
    _, _, jd = calculate_jd(write_report=False)
    platforms = normalize_months(taobao, meituan, jd)
    combined = summarize_same_store(platforms)
    if before != calculation_signature():
        raise ValueError("计算期间源文件或代码变化，请重新计算")
    if write_report:
        lines = ["# 三个平台同店月度余额核对", "", "同一厨房、人员和场地：淘宝闪购1340420983、美团外卖33128323、京东外卖23429767。", "",
                 "所有余额均已扣各平台食材、包装和推广费用，汇总时不再重复扣推广。尚未扣共同房租、水电、人工、税费等，不是净利润。",
                 "下限=三个平台余额下限之和，上限=三个平台余额上限之和；淘宝单值同时作为上下限，不取套餐区间中点。",
                 "只有三个平台同一完整自然月均有效才输出同店合计；缺数据不能视为零，部分平台小计不能代表全店。",
                 "美团6月推广含20天授权估算；淘宝推广按当前补充资料实际记录计算，不借用美团估算。各月须三个平台均通过完整性检查才输出同店合计。", "",
                 "## 同店月度汇总", "", table(combined), "", "## 各平台结果追溯", "", table(platforms)]
        path = PROJECT_DIR / "学习输出/三平台同店月度余额核对.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        print(combined.to_string(index=False))
        print(path)
    return platforms, combined


if __name__ == "__main__":
    main()
