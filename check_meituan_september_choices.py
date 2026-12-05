"""9月商品选择、单品购物篮实付和已知贡献；不推断顾客迁移。"""
from pathlib import Path
from decimal import Decimal as D
import re
import pandas as pd
from check_meituan_item_rules import main as read_items
from check_meituan_order_costs import summarize_orders, assign_business_dates
from check_meituan_campaign import TARGETS
from check_meituan_settlement import normalize_transactions
from check_meituan_balance import markdown_table
from check_same_store_balance import calculation_signature
from shop_analytics.meituan_exclusions import exclusion_reasons
from shop_analytics.jd import decimal_amount

ROOT = Path(__file__).resolve().parent
PERIODS = [("退出前", "2026-09-01", "2026-09-10"), ("退出后调价前", "2026-09-12", "2026-09-24"),
           ("调价后完整日", "2026-09-28", "2026-09-30"),
           ("星期匹配前期", "2026-09-04", "2026-09-10"), ("星期匹配后期", "2026-09-18", "2026-09-24")]
GROUPS = ["超级自选双拼", "固定组合双拼", "鳗鱼套餐", "单点鳗鱼饭", "猪排套餐", "单点猪排饭"]


def product_group(name, standard):
    """name为平台商品基础名字符串，standard为已核验候选标准商品字符串。
    返回6个关注组之一、双人餐或其他商品；套餐优先，不把套餐组件算成单点饭。
    固定组合双拼包含多种口味，只作类别观察，不假定是同一产品或相同成本。
    """
    if name in TARGETS:
        return TARGETS[name][0]
    if standard == "鲜切蒲烧鳗鱼饭":
        return "单点鳗鱼饭"
    if standard == "香酥厚切猪排饭":
        return "单点猪排饭"
    if "双拼" in name or "+" in str(standard) or "&" in name:
        return "固定组合双拼"
    return "其他商品"


def coupon_evidence(text):
    """text为单笔订单活动信息字符串。返回红包/券条款字典列表：
    券条款原文、商家承担、美团承担，金额Decimal或None。
    只提取原文明示的承担额，未出现不填0，不合计或分摊，不添加到账单收入。
    非券类活动留在完整活动信息中，不能据此列表称全单所有优惠。
    """
    if not isinstance(text, str):
        return []
    records = []
    for part in text.split("/"):
        if "红包" not in part and "券" not in part:
            continue
        row = {"券条款原文": part}
        for key in ["商家承担", "美团承担"]:
            match = re.search(re.escape(key)+r"[:：]\s*(\d+(?:\.\d+)?)元", part)
            row[key] = D(match[1]) if match else None
        records.append(row)
    return records


def main():
    """无参数。只读已核验订单、成本及9月账单，输出独立Markdown报告。
    销量覆盖全部真实出餐订单；金额样本仅单条单份商品，无混单收入分摊。
    返回(销量DataFrame,单条单份金额汇总DataFrame,逐单证据DataFrame)。
    逐单字段：订单编号、下单时间、经营归属日期、商品组、商品名称、实际组合、
    顾客整单实付、主账单应收、关联附加净额、已知净应收、成本下限/上限、
    已知贡献下限/上限、活动信息。金额单位元，贡献未扣日级推广及共同费用。
    """
    signature = calculation_signature()
    items, raw = read_items(False)
    dates = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    real = dates.loc[dates["订单状态"].eq("已完成") & exclusion_reasons(dates).eq("") & dates["经营归属日期"].between("2026-09-01", "2026-09-30")]
    items = items.loc[items["订单编号"].isin(real["订单编号"])].copy()
    if real["订单编号"].duplicated().any() or items.duplicated(["订单编号", "条目序号"]).any() or set(real["订单编号"]) != set(items["订单编号"]):
        raise ValueError("商品订单重复或覆盖不一致")
    raw = raw.loc[raw["订单编号"].isin(real["订单编号"])].copy()
    costs = summarize_orders(items, raw[["订单编号", "日期", "订单状态", "是否部分退款", "是否全额退款"]]).set_index("订单编号")
    if not costs["订单成本检查"].isin(["明细标准成本", "含缺选菜区间"]).all():
        raise ValueError("成本未通过")
    frames = []
    for p in sorted((ROOT/"源数据报表/2026-09/门店订单明细").glob("*.xlsx")):
        if p.name.startswith("~$"):
            continue
        frame = pd.read_excel(p, sheet_name="订单明细", dtype=str)
        frame["来源文件"], frame["来源行"] = str(p), range(2, len(frame)+2)
        frames.append(frame)
    ledger = normalize_transactions(pd.concat(frames, ignore_index=True))
    primary = ledger.loc[ledger["交易类型"].eq("外卖订单")].set_index("订单编号")["商家应收款"]
    net = ledger.groupby("订单编号")["商家应收款"].sum()
    if not set(real["订单编号"]).issubset(primary.index):
        raise ValueError("缺少主账单")
    items = items.merge(real[["订单编号", "经营归属日期"]], on="订单编号", validate="many_to_one")
    items["商品组"] = items.apply(lambda r: product_group(r["商品名称"], r["候选标准商品"]), axis=1)
    raw = raw.set_index("订单编号")
    singles, coupons = [], []
    for key, part in items.groupby("订单编号"):
        if len(part) != 1 or decimal_amount(part.iloc[0]["数量"]) != D(1):
            continue
        item = part.iloc[0]
        if item["商品组"] not in GROUPS:
            continue
        paid = decimal_amount(raw.loc[key, "订单实付"])
        if paid is None:
            raise ValueError("顾客实付无效")
        lo, hi = [decimal_amount(costs.loc[key, c]) for c in ["订单成本下限", "订单成本上限"]]
        activity = raw.loc[key, "活动信息"]
        singles.append({"订单编号": key, "下单时间": raw.loc[key, "下单时间"], "经营归属日期": item["经营归属日期"],
                        "商品组": item["商品组"], "商品名称": item["商品名称"], "实际组合": item["候选标准商品"],
                        "顾客整单实付": paid, "主账单应收": primary[key], "关联附加净额": net[key]-primary[key],
                        "已知净应收": net[key], "成本下限": lo, "成本上限": hi,
                        "已知贡献下限": net[key]-hi, "已知贡献上限": net[key]-lo, "活动信息": activity})
        for row in coupon_evidence(activity):
            coupons.append({"订单编号": key, "日期": item["经营归属日期"], "商品组": item["商品组"], **row})
    evidence = pd.DataFrame(singles)
    sales, money = [], []
    for label, start, end in PERIODS:
        count = len(real.loc[real["经营归属日期"].between(start, end)])
        days = len(pd.date_range(start, end))
        for group in GROUPS:
            part = items.loc[items["经营归属日期"].between(start, end) & items["商品组"].eq(group)]
            unit = evidence.loc[evidence["经营归属日期"].between(start, end) & evidence["商品组"].eq(group)]
            n = len(unit)
            sales.append({"阶段": label, "商品组": group, "天数": days, "全店订单": count,
                          "销售份数": int(part["数量"].sum()), "日均份数": float(part["数量"].sum())/days,
                          "涉及订单": part["订单编号"].nunique(), "订单占比": part["订单编号"].nunique()/count if count else None,
                          "单条单份金额样本": n})
            money.append({"阶段": label, "商品组": group, "样本数": n,
                          **{f"平均{c}": sum(unit[c], D(0))/D(n) if n else None for c in ["顾客整单实付", "已知净应收", "成本下限", "成本上限", "已知贡献下限", "已知贡献上限"]},
                          "最低实付": min(unit["顾客整单实付"]) if n else None,
                          "最高实付": max(unit["顾客整单实付"]) if n else None})
    sales, money = pd.DataFrame(sales), pd.DataFrame(money)
    names = items.groupby(["商品组", "商品名称", "候选标准商品"], as_index=False).agg(份数=("数量", "sum"))
    lines = ["# 美团9月商品选择与券后整单实付", "",
        "销量包含混合购物篮；金额只取单条单份该商品的订单，套餐算一个销售商品。未强行分摊混合购物篮收入。", "",
        "## 各阶段销量", *markdown_table(sales.round(4)), "",
        "## 单条单份金额样本", *markdown_table(money), "",
        "顾客整单实付包含订单层面的优惠及配送等收支，不是商品券后单价。固定双拼包含多种组合，样本均值变化可能来自组合或配送距离变化。", "",
        "已知净应收=9月下载账单中同订单所有流水净额；贡献=净应收-标准食材包装。平台补贴不再加一次。未分摊点金、代运营、共同费用；流水截至9月30日，10月补记调整未覆盖。", "",
        "## 优惠券与红包原文证据", *markdown_table(pd.DataFrame(coupons)), "",
        "未出现承担字段保留缺失，不默认平台承担全部费用；其他活动保留在下方完整原文。券金额不直接计入收入，也不据此推算平台补贴净增利润。", "",
        "## 逐单金额证据", *markdown_table(evidence), "",
        "## 分类与名称核对", *markdown_table(names), "",
        "## 限制与下一步",
        "- 比较9月1至10日与12至24日，11日退出过渡、25至26日歇业、27日调价混合均不放进主比较。28至30日单列，不能代表长期需求。",
        "- 4至10日与18至24日星期构成相同，仅为描述性复核，不是随机实验。",
        "- 无顾客级标识，不能断言同一批顾客从套餐转买单点，也不能将订单占比当转化率。",
        "- 鳗鱼套餐包含小串、小吃饮料，单点饭不包含同样内容；不能把整单价差解释为等价商品涨价。",
        "- 小样本不直接形成定价建议。当前不降价、不重新报名活动；先识别现价下有稳定销量且正贡献的候选，再检查完整成本及曝光。"]
    if signature != calculation_signature():
        raise ValueError("输入在计算中变化")
    path = ROOT/"学习输出/美团9月商品选择与券后实付.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(sales.round(4).to_string(index=False))
    print(money.to_string(index=False))
    print(pd.DataFrame(coupons).head(8).to_string(index=False))
    print(path)
    return sales, money, evidence


if __name__ == "__main__":
    main()
