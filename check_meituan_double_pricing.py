"""双拼历史单笔贡献与自行降价敏感性，不预测销量或直接修改价格。"""

from decimal import Decimal as D, ROUND_CEILING
from pathlib import Path
import pandas as pd

from check_meituan_balance import markdown_table
from check_meituan_item_rules import main as read_items
from check_meituan_product_mix import SELF_SELECT
from check_meituan_settlement import main as load_ledger
from check_meituan_campaign import find_activity
from shop_analytics.jd import decimal_amount
from shop_analytics.meituan_exclusions import exclusion_reasons

ROOT = Path(__file__).resolve().parent


def price_scenarios(contributions, base_price, prices):
    """contributions：已核验每订单贡献的非空数值序列，单位元（含关联费和食材包装，
    不含点金、代运营、共同费用）。base_price为历史基础展示价，本例19.9；
    prices为情景基础售价序列，仅接受0到base_price，不使用顾客整单实付替代。
    返回每售价一行DataFrame，全部字段：情景售价、单份降价额、样本订单数、
    原平均贡献、情景平均贡献、原销量下贡献合计、负贡献订单数、最低单笔贡献、
    最高单笔贡献、保住原贡献理论增幅、保住原贡献最少订单数、说明。
    假定每单净贡献减少全额价差，商品组合权重与其他费用不变，无平台补贴。
    门槛只保持本组原总贡献，不是店铺保本；新平均<=0时不提供伪造销量门槛。
    """
    values = [decimal_amount(v) for v in contributions]
    base = decimal_amount(base_price)
    if not values or any(v is None for v in values) or base is None or base <= 0:
        raise ValueError("贡献样本或基础价格无效")
    n, total = len(values), sum(values, D(0))
    mean = total/D(n)
    rows = []
    for raw_price in prices:
        price = decimal_amount(raw_price)
        if price is None or not D(0) <= price <= base:
            raise ValueError("情景售价须在0与基础价之间")
        discount = base-price
        adjusted = [v-discount for v in values]
        new_mean = sum(adjusted, D(0))/D(n)
        uplift, required = None, None
        note = "保持原商品组合与其他费用；不是销量预测"
        if mean <= 0:
            note = "原贡献非正，不能按增加销量保住正收益解释"
        elif new_mean <= 0:
            note = "情景平均贡献非正，单纯增加此类订单无法保住原正贡献"
        else:
            uplift = mean/new_mean-1
            required = int((total/new_mean).to_integral_value(rounding=ROUND_CEILING))
        rows.append({"情景售价": price, "单份降价额": discount, "样本订单数": n,
                     "原平均贡献": mean, "情景平均贡献": new_mean,
                     "原销量下贡献合计": sum(adjusted, D(0)),
                     "负贡献订单数": sum(v < 0 for v in adjusted),
                     "最低单笔贡献": min(adjusted), "最高单笔贡献": max(adjusted),
                     "保住原贡献理论增幅": uplift, "保住原贡献最少订单数": required, "说明": note})
    return pd.DataFrame(rows)


def main():
    """无参数，历史窗口8月26—31日（两项调价均完成）。只读账单和已核验成本，
    单条单份双拼样本，不分摊混合购物篮收入；返回逐单表与情景表，写Markdown。
    """
    ledger, _, _ = load_ledger(False)
    items, raw = read_items(False)
    raw = raw.loc[raw["订单状态"].eq("已完成") & exclusion_reasons(raw).eq("")].copy()
    raw["下单时间"] = pd.to_datetime(raw["下单时间"], errors="raise")
    raw = raw.loc[raw["下单时间"].between("2026-08-26", "2026-09-01", inclusive="left")].set_index("订单编号")
    primary = ledger.loc[ledger["交易类型"].eq("外卖订单")].set_index("订单编号")
    extras = ledger.loc[ledger["交易类型"].ne("外卖订单") & ledger["订单编号"].notna()]
    extra_sum = extras.groupby("订单编号")["商家应收款"].sum()
    records, coverage = [], []
    for key, part in items.loc[items["订单编号"].isin(raw.index)].groupby("订单编号"):
        target = part.loc[part["商品名称"].isin(SELF_SELECT)]
        if target.empty:
            continue
        single = len(part) == 1 and decimal_amount(part.iloc[0]["数量"]) == D(1)
        coverage.append({"订单编号": key, "分析范围": "单条单份样本" if single else "多条或多份，不分摊收入",
                         "活动信息": raw.loc[key, "活动信息"]})
        if not single:
            continue
        item, order = part.iloc[0], raw.loc[key]
        if key not in primary.index or item["核对状态"] != "明细标准成本可计算":
            raise ValueError("样本缺主账单或确定成本")
        cost = decimal_amount(item["条目标准成本"])
        if cost is None or cost < 0:
            raise ValueError("样本成本无效")
        bill, extra = primary.loc[key], extra_sum.get(key, D(0))
        activity = find_activity(order["活动信息"], item["商品名称"])
        if len(activity) != 1:
            coverage[-1].update({"分析范围": "价格证据不唯一，不纳入降价情景", "活动信息": order["活动信息"]})
            continue
        record = activity[0]
        effective = record["现价"]+(record["用户承担"] or D(0))
        if effective != D("19.9") or record["平台承担"] not in [None, D(0)]:
            coverage[-1].update({"分析范围": "其他优惠机制，不纳入降价情景", "活动信息": order["活动信息"]})
            continue
        records.append({"订单编号": key, "下单时间": order["下单时间"], "双拼组合": item["候选标准商品"],
            "商品活动价": effective, "顾客整单实付": decimal_amount(order["订单实付"]),
            "外卖订单应收": bill["商家应收款"], "佣金已含": decimal_amount(bill["佣金(实付)"]),
            "配送费已含": decimal_amount(bill["配送服务费(含补贴)"]), "附加交易净额": extra,
            "食材包装标准成本": cost, "已知单笔贡献": bill["商家应收款"]+extra-cost,
            "商品活动原文": record["原文"]})
    detail = pd.DataFrame(records)
    if detail.empty:
        raise ValueError("无可用样本")
    prices = [D("19.9"), D("19.4"), D("18.9"), D("17.9")]
    scenarios = price_scenarios(detail["已知单笔贡献"], D("19.9"), prices)
    combinations = []
    for name, group in detail.groupby("双拼组合"):
        for _, row in price_scenarios(group["已知单笔贡献"], D("19.9"), prices).iterrows():
            combinations.append({"双拼组合": name, **row.to_dict()})
    combo_table = pd.DataFrame(combinations)
    linked_extras = extras.loc[extras["订单编号"].isin(detail["订单编号"]), ["订单编号", "账单日期", "交易类型", "商家应收款"]]
    shown = scenarios.copy()
    shown["保住原贡献理论增幅"] = shown["保住原贡献理论增幅"].map(lambda v: f"{v:.2%}" if pd.notna(v) else "不适用")
    lines = ["# 超级自选双拼历史贡献与自行降价情景", "",
        "历史样本：2026年8月26—31日，美团33128323，剔除自刷、取消及确认未出餐；只取单条商品、购买一份双拼的订单。不是9月当前收益。", "",
        "## 样本范围", *markdown_table(pd.DataFrame(coverage)), "",
        "不把混合购物篮的整单收入强行分配给双拼。另排除商品活动价并非19.9元或商品活动仍含平台补贴的记录；支付红包等其他优惠机制不强行折算成同一价格情景。限定样本可能有选择偏差，不能外推为所有双拼订单或所有合法组合。", "",
        "## 整体情景", *markdown_table(shown), "",
        "19.4和18.9只是分别降0.5、1元的敏感性情景，不是推荐售价。19.9到17.9无平台2元补贴，假设商家净贡献减少全额2元。",
        "保住原贡献最少订单数=向上取整(原样本总贡献/新平均贡献)，限定同样六天、同样商品组合及费用条件；不是全店扭亏门槛，更不是可实现销量预测。",
        "## 分组合情景", *markdown_table(combo_table), "",
        "## 逐单证据", *markdown_table(detail), "",
        "## 独立附加交易", *markdown_table(linked_extras), "",
        "## 不可忽略的限制",
        "- 已知贡献=主账单应收+同订单独立附加交易净额-食材包装标准成本；佣金配送费已含在应收，不重复扣。",
        "- 关联流水截至8月31日；未提供9月账单，后续退款或调整可能尚未覆盖。",
        "- 点金、代运营、无订单号费用、房租人工水电及店主劳动未分摊，因此贡献为正不等于整店盈利。",
        "- 降价时佣金、推广等费用可能重新计费，但规则和活动叠加尚未重报价，本情景不假设任何费用返还或补贴。",
        "- 假设额外订单不改变选菜结构、不增加日级预算或其他容量成本；实际新增获客费用须另扣，不能用理论增单幅度承诺回本。",
        "- 平均值不能掩盖个别组合负贡献，须同时看负贡献订单数和最低贡献；小样本不提供精确价格弹性。",
        "- 本次不改平台售价、不修改成本表或历史账本，后续如要测试，应先核对平台实际到手报价与优惠叠加。"]
    path = ROOT/"学习输出/超级自选双拼历史贡献与降价情景.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(shown.to_string(index=False))
    print(detail[["双拼组合", "外卖订单应收", "附加交易净额", "食材包装标准成本", "已知单笔贡献"]].to_string(index=False))
    print(pd.DataFrame(coverage)["分析范围"].value_counts().to_string())
    print(path)
    return detail, scenarios


if __name__ == "__main__":
    main()
