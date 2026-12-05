"""订单大类结构比较：互斥归组，不推断真实用餐人数。"""

from pathlib import Path
from decimal import Decimal

import pandas as pd

from check_meituan_basket_change import basket_labels, compare_groups
from check_meituan_balance import main as load_daily, markdown_table
from check_meituan_item_rules import main as read_items
from check_meituan_package_bounds import BOUNDS
from check_meituan_product_mix import SELF_SELECT
from check_meituan_promotion_change import PERIODS, summarize_period
from check_meituan_receivable_drivers import summarize_receivable
from check_meituan_settlement import main as load_ledger


def classify_orders(items):
    """items：每商品条目一行的DataFrame，全部所需字段：订单编号(str)、
    条目序号、商品名称(str)、候选标准商品(str)、数量(正整数)、核对状态(str)。
    来源是read_items(False)返回的商品核验表，额外字段忽略。
    返回每订单一行，全部字段：订单编号、可见组合、组合说明、含缺选菜、
    购买单位数(以上见basket_labels)、订单大类(str)、可识别主食份数(int)。
    双人套餐每份计2份主食，单人套餐每份计1份，自选双拼每份计1份；
    普通饭类沿用标准名以饭结尾且非米饭的规则。不从小吃条目推算主食。
    归组优先级：双人套餐、多份主食、单人套餐、单份饭、其他商品。
    这只是销售结构，不是用餐人数或完整选菜还原。
    """
    labels = basket_labels(items)
    rows = []
    for order, group in items.groupby("订单编号"):
        mains, double, single = 0, False, False
        for _, row in group.iterrows():
            name, standard, qty = row["商品名称"], row["候选标准商品"], int(row["数量"])
            if name in BOUNDS:
                package = BOUNDS[name][0]
                if package in ["超值双人餐", "随心配双人餐"]:
                    double = True
                    mains += 2*qty
                elif package in ["猪排单人套餐", "鳗鱼单人套餐"]:
                    single = True
                    mains += qty
                else:
                    raise ValueError("新增套餐须确认分类")
            elif name in SELF_SELECT or (standard.endswith("饭") and standard != "米饭"):
                mains += qty
        category = ("含双人套餐" if double else "多份主食（无双人套餐）" if mains >= 2
                    else "单份单人套餐" if single else "单份饭" if mains == 1 else "其他商品")
        rows.append({"订单编号": order, "订单大类": category, "可识别主食份数": mains})
    return labels.merge(pd.DataFrame(rows), on="订单编号", validate="one_to_one")


def main():
    """无参数，读取核验日表、账单及商品；写Markdown，返回(大类对比,分解)。"""
    daily, _ = load_daily(False)
    ledger, _, _ = load_ledger(False)
    items, _ = read_items(False)
    categories = classify_orders(items)
    selected, audits = [], []
    for stage, start, end in [PERIODS[0], PERIODS[2]]:
        period = summarize_period(daily, start, end)
        _, audit = summarize_receivable(ledger, start, end, period["有效订单"])
        if audit["账单外卖订单数"] != audit["日报有效订单"]:
            raise ValueError("订单分母不一致")
        data = ledger.loc[ledger["交易类型"].eq("外卖订单") & ledger["账单日期"].between(start, end),
                          ["订单编号", "账单日期", "商家应收款"]].merge(categories, on="订单编号", how="left", validate="one_to_one", indicator=True)
        missing = data["_merge"].eq("left_only")
        data.loc[missing, "订单大类"] = "未纳入商品成本明细"
        data.loc[missing, "组合说明"] = "无成本商品明细，保留账单"
        data["阶段"] = stage
        if sum(data["商家应收款"]) != audit["账单应收合计"]:
            raise ValueError("收入合并未对平")
        audits.append({"阶段": stage, "订单数": len(data), "未匹配商品订单": int(missing.sum()),
                       "缺选菜订单": int(data["含缺选菜"].eq(True).sum()), "应收总额": sum(data["商家应收款"])})
        selected.append(data)
    orders = pd.concat(selected, ignore_index=True)
    after = orders.loc[orders["阶段"].eq("关闭后")]
    largest = after.sort_values("商家应收款", ascending=False).head(2)
    remaining = after.loc[~after["订单编号"].isin(largest["订单编号"]) ]
    before_orders = orders.loc[orders["阶段"].eq("关闭前")]
    sensitivity = pd.DataFrame([
        {"范围": label, "订单数": len(frame), "应收总额": sum(frame["商家应收款"]),
         "每单应收": sum(frame["商家应收款"])/Decimal(len(frame)) if len(frame) else None}
        for label, frame in [("关闭前全部", before_orders), ("关闭后全部", after),
                              ("关闭后暂不计应收最高两单", remaining)]])
    comparison, decomposition = compare_groups(orders[["订单编号", "阶段", "订单大类", "商家应收款"]].rename(columns={"订单大类": "组合说明"}))
    comparison = comparison.rename(columns={"组合说明": "订单大类"})
    displayed = comparison.copy()
    for col in ["前占比", "后占比"]:
        displayed[col] = displayed[col].map(lambda v: f"{v:.2%}")
    lines = ["# 美团订单大类结构前后对比", "",
        "关闭前8月14—20日；关闭后8月25—31日。单位元，按账单日期；仍使用日报有效订单作为分母。", "",
        "## 覆盖核验", *markdown_table(pd.DataFrame(audits)), "",
        "## 大类对比", *markdown_table(displayed), "",
        "## 每单应收变化分解", *markdown_table(decomposition), "",
        "## 大单敏感性对照", *markdown_table(sensitivity), "",
        "看到大单后追加的描述性检查：按关闭后应收金额取最高两笔，非预先约定阈值。正式账单和余额仍保留全部订单。只比较订单应收，不据此推断剔除后的利润或推广效果。",
        *markdown_table(largest[["订单编号", "账单日期", "组合说明", "可识别主食份数", "商家应收款"]]), "",
        "共同类别使用对称分解：平均占比乘组内均值变化、平均均值乘占比变化；单期类别另列。分项合计与整体应收变化对平。", "",
        "## 分类规则与限制",
        "1. 含双人套餐优先归组，包括双人套餐加其他商品的订单。",
        "2. 无双人套餐且可识别主食至少两份，归多份主食，含多份单人套餐或套餐加饭。",
        "3. 剩余含单人套餐归单份单人套餐；可加小吃饮料，但没有额外可识别主食。",
        "4. 剩余含一份饭归单份饭，可加其他非主食商品；其余归其他商品。米饭不算完整饭类。",
        "5. 自选双拼按一份饭计；主食份数来自已确认套餐规则或销售数量，不代表真实用餐人数。",
        "6. 缺少商品明细的账单单列、不补造成本。所有类别互斥，订单数及占比可相加。",
        "7. 类内仍有菜品、数量、加价选项、优惠和平台扣费差异。归类变粗后组内变化并不等于同款涨价；分解数值依赖分组粒度。",
        "8. 应收不等于利润；未在本表扣食材包装及独立推广等费用，不能据此推荐推广某类商品。", "",
        "## 逐单归类", *markdown_table(orders[["订单编号", "账单日期", "阶段", "订单大类", "组合说明", "可识别主食份数", "商家应收款"]])]
    path = Path(__file__).resolve().parent / "学习输出" / "美团订单大类结构前后对比.md"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(displayed.to_string(index=False))
    print(decomposition.to_string(index=False))
    print(sensitivity.to_string(index=False))
    print(path)
    return comparison, decomposition


if __name__ == "__main__":
    main()
