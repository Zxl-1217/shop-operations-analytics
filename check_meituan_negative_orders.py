"""负贡献订单的账面分步核对，不作广告因果或商品盈利归因。"""

from decimal import Decimal
import pandas as pd

from check_meituan_settlement import main as load_settlement
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import assign_business_dates, summarize_orders
from check_meituan_campaign import FLAGS
from check_same_store_balance import calculation_signature
from shop_analytics.jd import decimal_amount
from shop_analytics.config import PROJECT_DIR
from inspect_jd_reports import table


def explain_order(receivable, commission, delivery, adjustments, cost_low, cost_high):
    """六个金额参数，均为元，可转Decimal，禁止空值：
    receivable：外卖订单交易行商家应收款，已扣佣金配送费，不含独立附加交易。
    commission：佣金(实付)原始带符号值；delivery：配送服务费(含补贴)原始带符号值。
    adjustments：同订单其他交易商家应收款净额，退款为正、扣款为负，已净额汇总。
    cost_low/cost_high：整单食材包装标准成本上下限，含全部条目且已乘数量。
    返回字典字段：平台费前剩余下限/上限、平台费后剩余下限/上限、
    已知贡献下限/上限、贡献状态、账面阶段。均为整单金额，不再扣一次平台费。
    状态分为明确负贡献、跨零区间、非负；阶段仅描述按指定顺序扣费的账面结果，
    不是唯一经济原因，也不声称取消某费用即可保留原订单收入。
    """
    values = [decimal_amount(v) for v in [receivable, commission, delivery, adjustments, cost_low, cost_high]]
    if any(v is None for v in values):
        raise ValueError("订单金额缺失或无效")
    income, fee, shipping, extra, lo, hi = values
    if not Decimal(0) <= lo <= hi:
        raise ValueError("成本区间错误")
    before_lo, before_hi = income-fee-shipping-hi, income-fee-shipping-lo
    after_lo, after_hi = income-hi, income-lo
    final_lo, final_hi = after_lo+extra, after_hi+extra
    status = "明确负贡献" if final_hi < 0 else "跨零区间" if final_lo < 0 else "非负"
    stage = "未出现负贡献"
    if status == "跨零区间":
        stage = "选菜成本未知，暂不能判定是否为负"
    elif status == "明确负贡献":
        if before_hi < 0:
            stage = "扣平台费前已不足覆盖标准成本"
        elif after_hi < 0:
            stage = "扣平台费后已明确为负"
        elif after_lo >= 0:
            stage = "平台费后非负，关联附加交易后转负"
        else:
            stage = "平台费后跨零，关联附加交易后明确为负"
    return {"平台费前剩余下限":before_lo,"平台费前剩余上限":before_hi,
            "平台费后剩余下限":after_lo,"平台费后剩余上限":after_hi,
            "已知贡献下限":final_lo,"已知贡献上限":final_hi,"贡献状态":status,"账面阶段":stage}


def main():
    """无参数；核验全部账单，分析7月21至31日负贡献/跨零订单并输出报告。
    返回(逐单分解表, 阶段汇总表, 附加交易分类表)。
    逐单表字段：订单编号、日期、订单组、商品信息、成本下限/上限、外卖订单应收、
    佣金、配送服务费、附加交易净额、explain_order返回的8字段。
    阶段表字段：订单组、贡献状态、账面阶段、订单数、贡献合计下限/上限。
    交易分类表字段：贡献状态、交易类型、交易笔数、净额；只含负贡献及跨零订单的独立附加交易。
    来源精简字段均在调用处显式列出，不更改原始账单、成本或全店余额。
    """
    signature = calculation_signature()
    transactions, _, expected = load_settlement(write_report=False)
    items, raw = read_items(write_report=False)
    costs = summarize_orders(items, raw[["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]])
    dates = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    orders = raw[["订单编号", "商品信息", *FLAGS]].merge(dates[["订单编号", "经营归属日期"]], on="订单编号", validate="one_to_one")
    orders = orders.merge(costs[["订单编号", "订单成本下限", "订单成本上限", "订单成本检查"]], on="订单编号", validate="one_to_one")
    orders = orders.loc[orders["经营归属日期"].between("2026-07-21", "2026-07-31")]
    if not orders["订单成本检查"].isin(["明细标准成本", "含缺选菜区间"]).all():
        raise ValueError("成本未核验")
    primary = transactions.loc[transactions["交易类型"].eq("外卖订单")].set_index("订单编号")
    extras = transactions.loc[transactions["订单编号"].notna() & transactions["交易类型"].ne("外卖订单")]
    grouped = extras.groupby("订单编号")["商家应收款"].sum()
    records = []
    for _, order in orders.iterrows():
        number = order["订单编号"]
        if number not in primary.index:
            raise ValueError("缺外卖订单交易")
        bill = primary.loc[number]
        extra = grouped.get(number, Decimal(0))
        fee, delivery = decimal_amount(bill["佣金(实付)"]), decimal_amount(bill["配送服务费(含补贴)"])
        stages = explain_order(bill["商家应收款"],fee,delivery,extra,order["订单成本下限"],order["订单成本上限"])
        records.append({"订单编号":number,"日期":order["经营归属日期"],
                        "订单组":"有活动标记" if order[FLAGS].eq("是").any() else "无活动标记",
                        "商品信息":order["商品信息"],"成本下限":order["订单成本下限"],"成本上限":order["订单成本上限"],
                        "外卖订单应收":bill["商家应收款"],"佣金":fee,"配送服务费":delivery,"附加交易净额":extra,**stages})
    detail = pd.DataFrame(records)
    for _, row in expected.iterrows():
        group = detail.loc[detail["订单组"].eq(row["订单组"])]
        if len(group) != row["订单数"]:
            raise ValueError("分组订单数不一致")
        for side in ["下限", "上限"]:
            if abs(sum(group["已知贡献"+side],Decimal(0))/len(group)-row["每单已知贡献"+side]) > Decimal("0.0001"):
                raise ValueError("贡献未与上一步对平")
    problems = detail.loc[detail["贡献状态"].ne("非负")].sort_values("已知贡献上限")
    summary = problems.groupby(["订单组","贡献状态","账面阶段"],as_index=False).agg(
        订单数=("订单编号","size"),贡献合计下限=("已知贡献下限","sum"),贡献合计上限=("已知贡献上限","sum"))
    selected_extras = extras.loc[extras["订单编号"].isin(problems["订单编号"])].merge(
        problems[["订单编号","贡献状态"]], on="订单编号", validate="many_to_one")
    types = selected_extras.groupby(["贡献状态","交易类型"],as_index=False).agg(交易笔数=("商家应收款","size"),净额=("商家应收款","sum"))
    if signature != calculation_signature():
        raise ValueError("计算期间输入变化")
    def display(frame):
        return frame.map(lambda v:f"{v:.4f}" if isinstance(v,Decimal) else v.strftime("%Y-%m-%d") if isinstance(v,pd.Timestamp) else v)
    compact = ["订单编号","日期","订单组","成本下限","成本上限","外卖订单应收","佣金","配送服务费","附加交易净额","已知贡献下限","已知贡献上限","账面阶段"]
    lines = ["# 美团负贡献订单逐笔核对", "", "范围：7月21日至31日已完成且纳入成本的订单；关联交易读取至8月31日，保留费用退款。分组贡献与上一份账单报告对平。", "",
             "## 负贡献出现的账面阶段", "", table(display(summary)), "",
             "明确负贡献表示成本按下限计算仍为负；跨零区间表示缺选菜导致无法确定正负。不是净利润，尚未分摊点金、无订单号费用和共同期间费用。", "",
             "## 这些订单的附加交易", "", table(display(types)), "",
             "净额保留正负号；不能只累计扣费而漏掉退款。本表不含已在外卖订单应收中扣除的佣金及配送费，不能将它们再次作为额外扣款。", "",
             "## 明确负贡献订单", "", table(display(problems.loc[problems["贡献状态"].eq("明确负贡献"),compact])), "",
             "## 跨零区间订单", "", table(display(problems.loc[problems["贡献状态"].eq("跨零区间"),compact])), "",
             "## 商品与阶段追溯", "", table(display(problems)), "",
             "## 附加交易原始追溯", "", table(display(selected_extras[["订单编号","账单日期","交易类型","交易描述","商家应收款","来源文件","来源行"]])), "",
             "## 如何使用", "",
             "先查看平台费后仍非负、附加交易后转负的订单，核实联盟/推广收费规则与订单来源；不能因费用高就直接认定取消服务后仍有同样的订单。",
             "平台费后已为负的订单，应结合活动补贴、配送距离和整单商品组合核查，不能只归因于单一商品或平台费。套餐成本区间不取中点，具体选菜未知不补造。",
             "阶段顺序是账面分解，不是互斥经济原因。可控费用的调整仍需考虑销量、客群和活动资格影响。暂不改价格、不停投、不改变原始数据。"]
    path = PROJECT_DIR / "学习输出/美团负贡献订单逐笔核对.md"
    path.write_text("\n".join(lines),encoding="utf-8")
    print(table(display(summary)))
    print(table(display(types)))
    print(table(display(problems[compact].head(5))))
    print(path)
    return detail, summary, types


if __name__ == "__main__":
    main()
