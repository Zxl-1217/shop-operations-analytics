"""将美团6、7月原始日报收入拆为可对平的组成项。"""

from decimal import Decimal
import pandas as pd

from shop_analytics.config import PROJECT_DIR, SOURCE_DIR
from shop_analytics.jd import decimal_amount
from check_meituan_balance import main as calculate_meituan
from check_same_store_balance import calculation_signature
from inspect_jd_reports import table

BASE = ["商品原价", "包装费", "顾客配送费（跑腿/自配送）", "商家活动支出", "公益捐款", "其它支出",
        "优惠前总额", "补贴及支出", "营业收入", "有效订单"]
SERVICE = "平台服务费(含佣金和配送服务费)"
FACTORS = {"商品原价": 1, "包装费": 1, "顾客配送费（跑腿/自配送）": 1,
           "商家活动支出": -1, "公益捐款": -1, "统一平台服务费": -1, "其它支出扣除充值后": -1}


def normalize_report(raw):
    """raw：单份美团日报DataFrame，每门店日期一行，可包含不使用的其他列。
    必需字段：日期(YYYYMMDD)、门店id、BASE列出的10项；费用格式二选一：
    佣金及配送服务费两列，或平台服务费(含佣金和配送服务费)一列。
    两种格式同时存在且完整时必须一致；只存在不完整分项时报错。
    返回全部字段：日期(Timestamp)、BASE的10项(Decimal)、统一平台服务费、费用字段依据。
    只接受33128323；仅用户确认的2026-06-21允许空值按零，且非零冲突时报错。
    逐日核对优惠前总额、补贴及支出和营业收入三条恒等式，容差0.01元。
    """
    required = ["日期", "门店id", *BASE]
    if set(required) - set(raw.columns):
        raise ValueError("日报缺少必要字段")
    if not raw["门店id"].astype(str).eq("33128323").all():
        raise ValueError("门店不符")
    rows = []
    for _, source in raw.iterrows():
        date = pd.to_datetime(str(source["日期"]), format="%Y%m%d")
        fee_fields = [k for k in [SERVICE, "佣金", "配送服务费"] if k in raw.columns]
        zero = date == pd.Timestamp("2026-06-21")
        values = {k: decimal_amount(source[k]) for k in BASE + fee_fields}
        if zero:
            if any(v is not None and v != 0 for v in values.values()):
                raise ValueError("歇业零收支日期出现非零值")
            values = {k: Decimal(0) for k in values}
        if any(values[k] is None for k in BASE):
            raise ValueError("日报金额缺失，不能按零处理")
        total = values.get(SERVICE)
        parts = [values.get(k) for k in ["佣金", "配送服务费"]]
        separate = sum(parts) if all(v is not None for v in parts) else None
        if total is None and separate is None:
            raise ValueError("平台服务费缺失")
        if total is not None and separate is not None and abs(total - separate) > Decimal("0.01"):
            raise ValueError("两种服务费格式冲突")
        fee = total if total is not None else separate
        n = values["有效订单"]
        if n < 0 or n != int(n):
            raise ValueError("有效订单数无效")
        gross = sum(values[k] for k in list(FACTORS)[:3])
        expense = sum(values[k] for k in ["商家活动支出", "公益捐款", "其它支出"]) + fee
        for delta in [gross - values["优惠前总额"], expense - values["补贴及支出"],
                      values["优惠前总额"] - values["补贴及支出"] - values["营业收入"]]:
            if abs(delta) > Decimal("0.01"):
                raise ValueError(f"{date.date()}收入构成未对平")
        rows.append({"日期": date, **{k: values[k] for k in BASE}, "统一平台服务费": fee,
                     "费用字段依据": SERVICE if total is not None else "佣金+配送服务费"})
    result = pd.DataFrame(rows)
    if result.empty or result["日期"].duplicated().any():
        raise ValueError("日报为空或日期重复")
    return result


def main():
    """无参数，读取6、7月日报并与现有收入流水对平，输出(月度表, 每单因素表)。
    月度表字段：月份、有效订单、FACTORS的7项、主账户充值加回金额、充值还原后收入。
    每单因素表字段：构成项、6月每单金额、7月每单金额、每单收入影响。
    正影响表示增加收入；推广消耗、食材包装成本不在本次收入构成内。
    """
    signature = calculation_signature()
    frames, sources = [], []
    for path in sorted(SOURCE_DIR.glob("2026-0[67]/门店报表/美团外卖/*按天.csv")):
        try:
            raw = pd.read_csv(path, encoding="utf-8-sig", dtype={"日期": "string", "门店id": "string"})
        except UnicodeDecodeError:
            raw = pd.read_csv(path, encoding="gb18030", dtype={"日期": "string", "门店id": "string"})
        frames.append(normalize_report(raw))
        sources.append(str(path.relative_to(PROJECT_DIR)))
    if not frames:
        raise ValueError("未找到日报")
    data = pd.concat(frames, ignore_index=True)
    if data["日期"].duplicated().any():
        raise ValueError("跨文件日期重复")
    daily, _ = calculate_meituan(write_report=False)
    data = data.merge(daily[["日期", "主账户充值加回金额", "充值还原后收入", "核对状态"]], on="日期", how="left", validate="one_to_one")
    records = []
    for month in ["2026-06", "2026-07"]:
        group = data.loc[data["日期"].dt.strftime("%Y-%m").eq(month)].copy()
        period = pd.Period(month)
        if set(group["日期"]) != set(pd.date_range(period.start_time, period.end_time.normalize())) or not group["核对状态"].eq("可计算").all():
            raise ValueError("缺少完整有效月份")
        for field in ["主账户充值加回金额", "充值还原后收入"]:
            group[field] = group[field].map(decimal_amount)
            if group[field].isna().any():
                raise ValueError("收入或充值缺失")
        group["其它支出扣除充值后"] = group["其它支出"] - group["主账户充值加回金额"]
        restored = group["营业收入"] + group["主账户充值加回金额"]
        if (restored - group["充值还原后收入"]).abs().gt(Decimal("0.01")).any():
            raise ValueError("收入与既有流程未对平")
        record = {"月份": month}
        for field in ["有效订单", *FACTORS, "主账户充值加回金额", "充值还原后收入"]:
            record[field] = sum(group[field], Decimal(0))
        if record["有效订单"] <= 0:
            raise ValueError("零订单月份不能计算每单指标")
        records.append(record)
    a, b = records
    factors = []
    for key, sign in FACTORS.items():
        x, y = a[key] / a["有效订单"], b[key] / b["有效订单"]
        factors.append({"构成项": key, "6月每单金额": x, "7月每单金额": y, "每单收入影响": (y-x)*sign})
    expected = b["充值还原后收入"]/b["有效订单"] - a["充值还原后收入"]/a["有效订单"]
    if abs(sum(r["每单收入影响"] for r in factors) - expected) > Decimal("0.0001"):
        raise ValueError("每单因素未对平")
    factors.append({"构成项": "充值还原后收入（合计）", "6月每单金额": a["充值还原后收入"]/a["有效订单"],
                    "7月每单金额": b["充值还原后收入"]/b["有效订单"], "每单收入影响": expected})
    monthly, comparison = pd.DataFrame(records), pd.DataFrame(factors)
    if signature != calculation_signature():
        raise ValueError("计算期间输入发生变化")
    def display(frame):
        return frame.map(lambda v: f"{v:.4f}" if isinstance(v, Decimal) else v)
    lines = ["# 美团6至7月每单收入构成", "", "单位元；分母为日报有效订单，6月611单、7月592单。正影响增加收入，负影响减少收入。", "",
             table(display(comparison)), "", "## 核对关系", "",
             "优惠前总额=商品原价+包装费+顾客配送费（跑腿/自配送）。",
             "补贴及支出=商家活动支出+公益捐款+其它支出+统一平台服务费。",
             "充值还原后收入=优惠前总额-补贴及支出+主账户充值加回。以上关系逐日核验，容差0.01元，并与既有收入流程对平。",
             "6月服务费使用佣金+配送服务费；7月使用平台服务费(含佣金和配送服务费)，不能将7月缺少分项视作零，也不能拆出7月单独佣金的变化。",
             "6月21日仅按用户已确认的零收支处理，6月20日保留原始收支。负其它支出保留，不能截成零。", "",
             "## 解释边界", "",
             "商家活动支出每单增加是账面下降因素，不足以证明同一商品优惠力度提高，也可能受订单结构变化影响。商品原价不是顾客实付，不能据此认定顾客客单价上涨。",
             "包装费是收入侧报表收费，不是成本表中的包装耗材成本。其它支出扣除充值后仍混合保险、津贴联盟等项目，不全称为推广费。",
             "点金实际消耗未在此重复扣减；6月点金估算不影响本次未扣点金的收入构成。活动补贴、平台活动补贴等未作为独立加项，避免与已有恒等式重复计入。",
             "下一步应将商家活动规则变化与商品组合变化分开核对；目前仅确认金额变化，尚未判断促销是否带来增量订单。", "",
             "## 月度金额追溯", "", table(display(monthly)), "", "## 输入来源", "", *sources,
             "美团外卖推广充值记录.xlsx：只加回外卖主账户余额充值；其他方式不加回。原文件未修改。"]
    path = PROJECT_DIR / "学习输出/美团6至7月每单收入构成.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(table(display(comparison)))
    print(table(display(monthly)))
    print(path)
    return monthly, comparison


if __name__ == "__main__":
    main()
