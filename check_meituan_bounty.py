"""6至8月赏金联盟账单订单观察，不推断广告增量收益。"""

from decimal import Decimal, ROUND_HALF_UP
import pandas as pd

from check_meituan_settlement import main as load_settlement
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import assign_business_dates, summarize_orders
from check_same_store_balance import calculation_signature
from shop_analytics.config import PROJECT_DIR
from shop_analytics.jd import decimal_amount
from inspect_jd_reports import table


def identify_plan(online_paid, offline_paid, signed_fee):
    """三个参数均为账单交易行金额：用户线上支付金额、用户线下支付金额、商家应收款。
    返回计划标签字符串；根据用户确认的6%常规和50%限时计划逐笔匹配到分。
    支付金额非负、合计大于0、扣费为负才匹配；未知费率、退款或两种比例均吻合时
    返回待核验，不按时间猜测、不将关闭后到账交易自动删除。
    """
    online, offline, fee = [decimal_amount(v) for v in [online_paid,offline_paid,signed_fee]]
    if any(v is None for v in [online,offline,fee]):
        return "待核验"
    if online < 0 or offline < 0 or online+offline <= 0 or fee >= 0:
        return "待核验"
    matches = [name for rate,name in [(Decimal('.06'),"常规推广6%"),(Decimal('.50'),"限时爆单50%")]
               if ((online+offline)*rate).quantize(Decimal('.01'),rounding=ROUND_HALF_UP) == -fee]
    return matches[0] if len(matches) == 1 else "待核验"


def summarize_cohorts(orders):
    """orders：DataFrame，每成本纳入订单一行，全部输入字段：订单编号、月份、
    联盟交易笔数、联盟交易净额、订单关联净应收、成本下限、成本上限。
    联盟交易净额为带符号金额，扣费为负、退款为正，净应收已包含它，不再重复扣。
    月份按经营归属日；0笔交易表示已下载流水未见联盟记录，不表示从未参加。

    返回每月每组一行，全部字段：月份、订单组、订单数、联盟交易笔数、联盟净费用、
    每单联盟净费用、贡献合计下限、贡献合计上限、每单贡献下限、每单贡献上限、
    明确负贡献单数、明确负贡献比例、跨零区间单数、账面扣联盟后转负单数。
    最后一列仅统计加回联盟净费用后下限非负、实际扣费后上限负的订单，非因果预测。
    """
    data = orders.copy()
    if data.empty or data[["订单编号", "月份"]].isna().any().any() or data["订单编号"].duplicated().any():
        raise ValueError("订单为空、关键字段缺失或订单重复")
    for field in ["联盟交易笔数", "联盟交易净额", "订单关联净应收", "成本下限", "成本上限"]:
        data[field] = data[field].map(decimal_amount)
        if data[field].isna().any():
            raise ValueError("金额或交易笔数无效")
    for _, row in data.iterrows():
        if row["联盟交易笔数"] < 0 or row["联盟交易笔数"] != int(row["联盟交易笔数"]):
            raise ValueError("交易笔数须为非负整数")
        if row["联盟交易笔数"] == 0 and row["联盟交易净额"] != 0:
            raise ValueError("无交易却有金额")
        if not Decimal(0) <= row["成本下限"] <= row["成本上限"]:
            raise ValueError("成本区间错误")
    data["订单组"] = data["联盟交易笔数"].gt(0).map({True:"有赏金联盟记录", False:"未见赏金联盟记录"})
    data["贡献下限"] = data["订单关联净应收"] - data["成本上限"]
    data["贡献上限"] = data["订单关联净应收"] - data["成本下限"]
    rows = []
    for (month, label), group in data.groupby(["月份", "订单组"]):
        n = len(group)
        fee = -sum(group["联盟交易净额"], Decimal(0))
        low, high = sum(group["贡献下限"],Decimal(0)), sum(group["贡献上限"],Decimal(0))
        negative = group["贡献上限"].lt(0)
        flips = negative & (group["贡献下限"]-group["联盟交易净额"]).ge(0)
        rows.append({"月份":month,"订单组":label,"订单数":n,"联盟交易笔数":int(sum(group["联盟交易笔数"])),
                     "联盟净费用":fee,"每单联盟净费用":fee/n,"贡献合计下限":low,"贡献合计上限":high,
                     "每单贡献下限":low/n,"每单贡献上限":high/n,"明确负贡献单数":int(negative.sum()),
                     "明确负贡献比例":Decimal(int(negative.sum()))/n,
                     "跨零区间单数":int((group["贡献下限"].lt(0)&group["贡献上限"].ge(0)).sum()),
                     "账面扣联盟后转负单数":int(flips.sum())})
    return pd.DataFrame(rows)


def main():
    """无参数；沿用账单逐日核验，覆盖6至8月成本订单，返回(分组表,订单表,联盟流水审计表)。
    原始数据不修改，金额取已下载至8月31日的交易，8月可能缺9月补记退款。
    订单表全部字段为summarize_cohorts的7列，加经营归属日期、商品信息、订单成本检查、
    外卖订单应收、佣金、配送服务费、推广计划；联盟审计保留normalize_transactions原始字段并增加推广计划、纳入成本比较。
    """
    signature = calculation_signature()
    transactions, _, _ = load_settlement(write_report=False)
    alliance = transactions.loc[transactions["交易类型"].str.contains("赏金",na=False)].copy()
    if not alliance["交易类型"].isin(["赏金联盟服务费"]).all():
        raise ValueError("出现新的赏金交易类型，需确认是否含退款")
    alliance["推广计划"] = alliance.apply(lambda r:identify_plan(r["用户线上支付金额"],r["用户线下支付金额"],r["商家应收款"]),axis=1)
    if alliance["推广计划"].eq("待核验").any():
        raise ValueError("联盟收费无法唯一匹配已确认的6%或50%计划")
    items, raw = read_items(write_report=False)
    costs = summarize_orders(items, raw[["订单编号","日期","订单状态","是否部分退款","是否全额退款"]])
    dates = assign_business_dates(raw[["门店id","订单编号","日期","订单状态","是否预订单","完成时间"]])
    data = costs.merge(dates[["订单编号","经营归属日期"]],on="订单编号",validate="one_to_one")
    data = data.loc[data["经营归属日期"].between("2026-06-01","2026-08-31")]
    if not data["订单成本检查"].isin(["明细标准成本","含缺选菜区间"]).all():
        raise ValueError("成本未核验")
    data = data.rename(columns={"订单成本下限":"成本下限","订单成本上限":"成本上限"})
    data = data.merge(raw[["订单编号","商品信息"]],on="订单编号",validate="one_to_one")
    primary = transactions.loc[transactions["交易类型"].eq("外卖订单")].set_index("订单编号")
    net = transactions.loc[transactions["订单编号"].notna()].groupby("订单编号")["商家应收款"].sum()
    for source, target in [("商家应收款","外卖订单应收"),("佣金(实付)","佣金"),("配送服务费(含补贴)","配送服务费")]:
        data[target] = data["订单编号"].map(primary[source]).map(decimal_amount)
        if data[target].isna().any():
            raise ValueError("成本订单缺结算主记录")
    data["订单关联净应收"] = data["订单编号"].map(net)
    counts = alliance.groupby("订单编号").size()
    fees = alliance.groupby("订单编号")["商家应收款"].sum()
    data["联盟交易笔数"] = data["订单编号"].map(counts).fillna(0).astype(int)
    data["联盟交易净额"] = data["订单编号"].map(fees).map(lambda v:Decimal(0) if pd.isna(v) else v)
    data["月份"] = data["经营归属日期"].dt.strftime("%Y-%m")
    plans = alliance.groupby("订单编号")["推广计划"].agg(lambda s:s.iloc[0] if s.nunique()==1 else "多计划订单")
    data["推广计划"] = data["订单编号"].map(plans).fillna("未见赏金联盟记录")
    columns = ["订单编号","月份","联盟交易笔数","联盟交易净额","订单关联净应收","成本下限","成本上限"]
    summary = summarize_cohorts(data[columns])
    plan_tables, total_tables = [], []
    for plan, group in data.loc[data["联盟交易笔数"].gt(0)].groupby("推广计划"):
        plan_tables.append(summarize_cohorts(group[columns]).assign(推广计划=plan))
        total_tables.append(summarize_cohorts(group[columns].assign(月份="6至8月合计")).assign(推广计划=plan))
    plan_summary = pd.concat(plan_tables,ignore_index=True)
    plan_totals = pd.concat(total_tables,ignore_index=True)
    alliance["纳入成本比较"] = alliance["订单编号"].isin(data["订单编号"])
    excluded = alliance.loc[~alliance["纳入成本比较"]]
    if abs(-sum(summary["联盟净费用"],Decimal(0))+sum(excluded["商家应收款"],Decimal(0))-sum(alliance["商家应收款"],Decimal(0))) > Decimal("0.0001"):
        raise ValueError("联盟费用拆分未对平")
    bill_month = alliance.assign(账单月份=alliance["账单日期"].dt.strftime("%Y-%m")).groupby("账单月份",as_index=False).agg(
        交易笔数=("商家应收款","size"),交易净额=("商家应收款","sum"))
    if signature != calculation_signature():
        raise ValueError("计算期间输入变化")
    def display(frame):
        result = frame.map(lambda v:f"{v:.4f}" if isinstance(v,Decimal) else v.strftime("%Y-%m-%d") if isinstance(v,pd.Timestamp) else v)
        if "明确负贡献比例" in frame:
            result["明确负贡献比例"] = frame["明确负贡献比例"].map(lambda v:f"{v:.2%}")
        return result
    detail_columns = columns + ["经营归属日期","商品信息","订单成本检查","外卖订单应收","佣金","配送服务费","推广计划"]
    plan_columns = ["推广计划","月份","订单数","联盟净费用","每单联盟净费用","贡献合计下限","贡献合计上限","每单贡献下限","每单贡献上限","明确负贡献单数","明确负贡献比例","跨零区间单数"]
    lines = ["# 美团6至8月赏金联盟订单全量观察", "", "以实际交易是否出现赏金联盟服务费分组，不推断订单来源或参加资格。订单月份按经营归属日期，账单费用按账单日期另列。", "",
             "## 按用户确认的推广计划拆分", "", table(display(plan_totals[plan_columns])), "", table(display(plan_summary[plan_columns])), "",
             "用户已确认50%来自限时【美团爆单活动】优质商家账单秘笈，8月22日关闭；6%常规推广仍开启。按交易支付合计乘费率、四舍五入到分匹配，账单本身未提供计划ID；退款或新费率需重新核验。",
             "常规比例最低6%；限时比例50%-100%、名额5-30人/日；两种计划不能限制参与商品。这些是用户提供的当时规则，不作为未来平台规则保证。不建议用限制低毛利商品的方法解决当前计划费用问题。",
             "下表合并联盟只是历史总量对照，不可再用其负贡献比例评价6%常规推广。", "",
             "## 全部成本订单对照", "", table(display(summary)), "",
             "贡献=已下载关联交易净应收-食材包装标准成本。已扣佣金、配送、保险、联盟等有订单号的费用，未分摊点金、无订单号费用及房租人工。区间不取中点，不称净利润。",
             "负贡献比例只统计贡献上限仍小于0的订单；跨零单独列出，不能全部当作亏损或盈利。未见联盟记录组不等于纯自然流量，仍可能有其他推广费用。", "",
             "## 费用覆盖核对", "", table(display(bill_month)), "",
             f"联盟交易共{len(alliance)}笔，未纳入成本比较{len(excluded)}笔。订单比较采用截至8月31日的全部关联交易，包括跨月退款；8月末可能尚有9月补记交易，因此不是最终结清金额。",
             "账面扣联盟后转负单数仅表示保持实际收入和所有其他费用不变、加回该项费用时结果转为非负，不代表退出联盟后订单仍会存在。", "",
             "## 未纳入比较的联盟交易", "", table(display(excluded[["账单日期","订单编号","交易描述","商家应收款"]])), "",
             "## 解读限制", "",
             "费用除订单数为平均费用，不是佣金率。两类收费按用户确认口径匹配，但订单商品、客群及成本区间分布不同，不能把每单差额解释为联盟因果效果或增量ROI。常规样本较少，不能仅因这些订单贡献为正就建议扩大投放。",
             "先观察联盟全部订单贡献总额及负贡献比例，再核查高费用订单收费规则；不能只挑负贡献样本，也不能只看成交量。代运营已按下载账单为准，不追加口述推算费用。", "",
             "## 联盟订单逐笔结果", "", table(display(data.loc[data["联盟交易笔数"].gt(0),detail_columns])), "",
             "## 联盟交易原文", "", table(display(alliance[["账单日期","订单编号","交易描述","商家应收款","来源文件","来源行","纳入成本比较"]]))]
    path = PROJECT_DIR / "学习输出/美团赏金联盟全量订单对比.md"
    path.write_text("\n".join(lines),encoding="utf-8")
    print(table(display(summary)))
    print(table(display(bill_month)))
    print(table(display(plan_totals[plan_columns])))
    print('excluded',len(excluded))
    print(path)
    return summary, data[detail_columns], alliance


if __name__ == "__main__":
    main()
