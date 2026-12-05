"""账单交易流水核验及7月活动订单已知贡献，不重复扣除平台费。"""

from decimal import Decimal
import pandas as pd

from shop_analytics.config import PROJECT_DIR, SOURCE_DIR
from shop_analytics.jd import decimal_amount
from check_same_store_balance import calculation_signature
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import assign_business_dates, summarize_orders
from check_meituan_campaign import FLAGS
from inspect_jd_reports import table

CORE = ["门店id", "订单号", "账单日期", "交易类型", "交易描述", "商家应收款"]
PARTS = ["商品总价", "打包费", "商家对顾客的活动补贴", "平台服务费(含佣金和配送服务费)", "公益捐款", "用户支付配送费"]


def normalize_transactions(raw):
    """raw：账单交易DataFrame，每行一笔交易，绝非每行一笔订单。
    全部必需字段：CORE的6列、PARTS的6列、佣金(实付)、配送服务费(含补贴)、来源文件、来源行。
    文件读取器保留其他原始字段；订单号必须按文本读取，无订单号用'-'保留。
    返回保留全部字段，商家应收款转Decimal、账单日期转Timestamp，新增订单编号：
    数字订单号加'ID:'，无订单号为None。其他金额原文保留，不擅自取绝对值。
    外卖订单行单独核验应收款=PARTS带符号合计，及平台费=佣金+配送费；
    只有该行的打包费'-'按0核验，空值或其他关键金额缺失拒绝。容差0.01元。
    """
    required = list(dict.fromkeys(CORE + PARTS + ["佣金(实付)", "配送服务费(含补贴)", "来源文件", "来源行"]))
    if set(required) - set(raw.columns) or raw.empty:
        raise ValueError("交易流水为空或缺字段")
    data = raw.copy()
    if not data["门店id"].eq("33128323").all():
        raise ValueError("门店不符")
    if data[["交易类型", "交易描述", "账单日期"]].isna().any().any():
        raise ValueError("交易标识缺失")
    if not data["订单号"].map(lambda v: isinstance(v, str) and (v == "-" or v.isdecimal())).all():
        raise ValueError("订单号必须是完整数字文本或明确的'-'")
    if data.duplicated(["来源文件", "来源行"]).any():
        raise ValueError("相同来源行重复导入")
    data["商家应收款"] = data["商家应收款"].map(decimal_amount)
    if data["商家应收款"].isna().any():
        raise ValueError("商家应收款缺失或无效")
    data["账单日期"] = pd.to_datetime(data["账单日期"], errors="raise").dt.normalize()
    if data["账单日期"].isna().any():
        raise ValueError("账单日期缺失")
    data["订单编号"] = data["订单号"].map(lambda v: None if v == "-" else "ID:" + v)
    external = data.loc[data["交易类型"].eq("外卖订单")]
    if external["订单编号"].isna().any() or external["订单编号"].duplicated().any():
        raise ValueError("外卖订单主记录订单号缺失或重复")
    for _, row in external.iterrows():
        values = {k: decimal_amount(0 if k == "打包费" and row[k] == "-" else row[k])
                  for k in PARTS + ["佣金(实付)", "配送服务费(含补贴)"]}
        if any(v is None for v in values.values()):
            raise ValueError("外卖订单金额缺失")
        if abs(sum(values[k] for k in PARTS) - row["商家应收款"]) > Decimal("0.01"):
            raise ValueError("外卖订单应收款未对平")
        if abs(values[PARTS[3]] - values["佣金(实付)"] - values["配送服务费(含补贴)"]) > Decimal("0.01"):
            raise ValueError("平台费分项未对平")
    return data


def main(write_report=True):
    """write_report：bool，True写报告，False只返回核验数据，不写文件或打印汇总。
    核验6至8月全部账单，再计算7月21至31日分组已知贡献。
    输出Markdown，返回(规范化交易表, 日对账表, 活动组汇总表)。
    日对账字段：账单日期、账单交易净额、日报营业收入、差额。
    分组字段：订单组、订单数、每单外卖订单应收、每单关联附加交易净额、
    每单已知净应收、每单已知贡献下限/上限、明确负贡献单数、跨零区间单数。
    已知贡献=截至已下载8月31日的订单关联净应收-成本；未分摊无订单号费用及点金推广。
    """
    signature = calculation_signature()
    frames, source_names = [], []
    for path in sorted(SOURCE_DIR.glob("2026-0[678]/门店订单明细/*.xlsx")):
        if path.name.startswith("~$"):
            continue
        raw = pd.read_excel(path, sheet_name="订单明细", dtype=str)
        raw["来源文件"] = str(path.relative_to(PROJECT_DIR))
        raw["来源行"] = range(2, len(raw)+2)
        frames.append(raw)
        source_names.append(str(path.relative_to(PROJECT_DIR)))
    if len(frames) != 3:
        raise ValueError("当前导入要求6、7、8月各一份账单，新增文件需先确认覆盖范围")
    transactions = normalize_transactions(pd.concat(frames, ignore_index=True))
    daily_frames = []
    for path in SOURCE_DIR.glob("2026-0[678]/门店报表/美团外卖/*按天.csv"):
        daily_frames.append(pd.read_csv(path, encoding="gb18030", dtype={"门店id": "string"}))
    daily = pd.concat(daily_frames, ignore_index=True)
    if not daily["门店id"].eq("33128323").all() or daily["日期"].duplicated().any():
        raise ValueError("日报门店或日期重复")
    daily["日期"] = pd.to_datetime(daily["日期"].astype(str), format="%Y%m%d")
    expected = set(pd.date_range("2026-06-01", "2026-08-31"))
    if set(daily["日期"]) != expected or not set(transactions["账单日期"]).issubset(expected):
        raise ValueError("账单或日报日期覆盖异常")
    grouped = transactions.groupby("账单日期")["商家应收款"].sum()
    checks = []
    for _, row in daily.iterrows():
        value = decimal_amount(row["营业收入"])
        if row["日期"] == pd.Timestamp("2026-06-21") and (value is None or value == 0):
            value = Decimal(0)
        if value is None:
            raise ValueError("日报收入缺失")
        total = grouped.get(row["日期"], Decimal(0))
        checks.append({"账单日期": row["日期"], "账单交易净额": total, "日报营业收入": value, "差额": total-value})
    checks = pd.DataFrame(checks).sort_values("账单日期")
    if checks["差额"].abs().gt(Decimal("0.01")).any():
        raise ValueError("账单与日报未逐日对平：\n"+checks.loc[checks["差额"].abs().gt(Decimal("0.01"))].to_string())
    items, raw_orders = read_items(write_report=False)
    assigned = assign_business_dates(raw_orders[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    costs = summarize_orders(items, raw_orders[["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]])
    selected = raw_orders.merge(assigned[["订单编号", "经营归属日期"]], on="订单编号", validate="one_to_one")
    selected = selected.loc[selected["经营归属日期"].between("2026-07-21", "2026-07-31") & selected["订单状态"].eq("已完成")]
    selected = selected[["订单编号", *FLAGS]].merge(costs[["订单编号", "订单成本下限", "订单成本上限", "订单成本检查"]], on="订单编号", how="left", validate="one_to_one")
    if not selected["订单成本检查"].isin(["明细标准成本", "含缺选菜区间"]).all() or not selected[FLAGS].isin(["是", "否"]).all().all():
        raise ValueError("成本或活动标记未通过")
    primary = transactions.loc[transactions["交易类型"].eq("外卖订单")].set_index("订单编号")["商家应收款"]
    linked = transactions.loc[transactions["订单编号"].notna()]
    net = linked.groupby("订单编号")["商家应收款"].sum()
    selected["外卖订单应收"] = selected["订单编号"].map(primary)
    selected["已知净应收"] = selected["订单编号"].map(net)
    if selected[["外卖订单应收", "已知净应收"]].isna().any().any():
        raise ValueError("活动比较订单未匹配到账单主记录")
    selected["关联附加交易净额"] = selected["已知净应收"] - selected["外卖订单应收"]
    selected["已知贡献下限"] = selected["已知净应收"] - selected["订单成本上限"]
    selected["已知贡献上限"] = selected["已知净应收"] - selected["订单成本下限"]
    selected["订单组"] = selected[FLAGS].eq("是").any(axis=1).map({True:"有活动标记",False:"无活动标记"})
    summaries = []
    for label, group in selected.groupby("订单组"):
        row = {"订单组":label,"订单数":len(group)}
        for key in ["外卖订单应收", "关联附加交易净额", "已知净应收", "已知贡献下限", "已知贡献上限"]:
            row["每单"+key] = sum(group[key], Decimal(0))/len(group)
        row["明确负贡献单数"] = int(group["已知贡献上限"].lt(0).sum())
        row["跨零区间单数"] = int((group["已知贡献下限"].lt(0) & group["已知贡献上限"].ge(0)).sum())
        summaries.append(row)
    summary = pd.DataFrame(summaries)
    types = transactions.groupby("交易类型", as_index=False).agg(交易行数=("商家应收款","size"),净额=("商家应收款","sum"))
    unmatched = linked.loc[~linked["订单编号"].isin(raw_orders["订单编号"]), ["账单日期","订单编号","交易类型","商家应收款"]]
    fees = transactions.loc[transactions["交易类型"].eq("代运营服务"), ["账单日期","交易描述","商家应收款"]]
    if signature != calculation_signature():
        raise ValueError("计算期间输入变化")
    if not write_report:
        return transactions, checks, summary
    def display(frame):
        return frame.map(lambda v:f"{v:.4f}" if isinstance(v,Decimal) else v.strftime("%Y-%m-%d") if isinstance(v,pd.Timestamp) else v)
    lines = ["# 美团账单流水与活动订单已知贡献", "", f"导入{len(transactions)}笔交易，覆盖6至8月账单；92天按账单日期与日报营业收入对平。所有金额保留正负号，原始文件未修改。", "",
             "## 7月21至31日活动订单", "", table(display(summary)), "",
             "已知净应收=同订单号所有已下载交易的商家应收款合计，包含跨月费用退款。已知贡献=已知净应收-整单食材包装标准成本。佣金和配送服务费已含在外卖订单应收款中，不再重复扣。",
             "这是截至8月31日已下载流水的订单关联贡献，不是净利润；未分摊无订单号费用、点金推广、房租人工等，后续补记退款仍可能改变结果。两组商品和客群不同，不代表活动因果效果。", "",
             "## 字段口径与恒等式", "",
             "订单号是文本，与原订单编号去掉ID:后匹配，不能转浮点。一个订单可有多笔交易，结算id不是逐笔唯一ID，不能据此去重。",
             "外卖订单行：商家应收款=商品总价+打包费+商家对顾客的活动补贴+平台服务费+公益捐款+用户支付配送费。费用为负数，不能再作减法。该恒等式及平台服务费=佣金(实付)+配送服务费(含补贴)已逐条核验。",
             "美团活动补贴不再次加到这条已对平的公式中；保险、联盟、站外推广等为独立交易，须按订单号另行汇总。主账户充值和代运营等无订单号记录保留在全店账，不强行分摊。",
             "打包费列中的'-'仅在外卖订单恒等式核验时按无收费0解释，空值不自动补0。账单日期用于日报核对，经营归属日期用于订单选择，二者不混用。", "",
             "## 全部交易类型", "", table(display(types)), "", "## 无法关联现有订单的交易", "", table(display(unmatched)), "",
             "这些交易保留在日账，不删去；可能涉及分析期外订单，未直接归到活动订单。", "",
             "## 代运营实际扣费", "", table(display(fees)), "",
             "用户已确认代运营费用以下载账单为准。8月实际流水合计592.36元：8月10日无记录，8月31日增加归属8月30日的流水抽佣2.46元。不补造25元，也不重复扣费；9月账单未提供，不能据此更新9月费用。", "",
             "## 每日对账", "", table(display(checks)), "", "## 比较订单逐笔结果", "", table(display(selected)), "",
             "## 来源", "", *source_names]
    path = PROJECT_DIR / "学习输出/美团账单流水及活动订单贡献核对.md"
    path.write_text("\n".join(lines),encoding="utf-8")
    print(table(display(summary)))
    print('transactions',len(transactions),'days',len(checks),'unmatched_transactions',len(unmatched))
    print(table(display(unmatched.head(8))))
    print(path)
    return transactions, checks, summary


if __name__ == "__main__":
    main()
