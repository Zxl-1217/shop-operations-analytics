"""京东已确认取消订单及套餐规则；成本区间不单独代表经营余额。"""

from decimal import Decimal
from itertools import combinations_with_replacement, product

import pandas as pd

from inspect_jd_reports import ROOT, load_reports, parse_items, table
from check_meituan_item_rules import pair_candidates

CONFIRMED_CANCELLED = frozenset({
    "3534426006628894", "3541449008170494", "3543413019545605", "3551449001634751",
    "3563499002088762", "3575291006539519", "3582446019159826", "3583446003245157",
    "3610451005850312", "3614487015438514", "3620433011304263",
})

# 每行只包含用户逐项提供的组合；不是把所有主料任意两两组合。
PAIR_TEXT = """厚切猪排+厚切猪排
厚切猪排+日式烤肉
厚切猪排+照烧鸡肉
厚切猪排+海味蟹柳
厚切猪排+酥香鳕鱼
厚切猪排+天妇罗虾
厚切猪排+蒲烧鳗鱼
厚切猪排+酥炸鸡排
日式烤肉+日式烤肉
日式烤肉+照烧鸡肉
日式烤肉+海味蟹柳
日式烤肉+酥香鳕鱼
日式烤肉+天妇罗虾
日式烤肉+蒲烧鳗鱼
日式烤肉+酥炸鸡排
照烧鸡肉+照烧鸡肉
照烧鸡肉+海味蟹柳
照烧鸡肉+酥香鳕鱼
照烧鸡肉+天妇罗虾
照烧鸡肉+蒲烧鳗鱼
照烧鸡肉+酥炸鸡排
咖喱鸡肉+厚切猪排
咖喱鸡肉+日式烤肉
咖喱鸡肉+照烧鸡肉
咖喱鸡肉+海味蟹柳
咖喱鸡肉+酥香鳕鱼
咖喱鸡肉+天妇罗虾
咖喱鸡肉+蒲烧鳗鱼
咖喱鸡肉+酥炸鸡排
咖喱牛肉+厚切猪排
咖喱牛肉+日式烤肉
咖喱牛肉+照烧鸡肉
咖喱牛肉+海味蟹柳
咖喱牛肉+酥香鳕鱼
咖喱牛肉+天妇罗虾
咖喱牛肉+蒲烧鳗鱼
咖喱牛肉+酥炸鸡排
番茄牛肉+厚切猪排
番茄牛肉+日式烤肉
番茄牛肉+照烧鸡肉
番茄牛肉+海味蟹柳
番茄牛肉+酥香鳕鱼
番茄牛肉+天妇罗虾
番茄牛肉+蒲烧鳗鱼
番茄牛肉+酥炸鸡排
海味蟹柳+海味蟹柳
海味蟹柳+酥香鳕鱼
海味蟹柳+天妇罗虾
海味蟹柳+蒲烧鳗鱼
海味蟹柳+酥炸鸡排
酥香鳕鱼+酥香鳕鱼
酥香鳕鱼+天妇罗虾
酥香鳕鱼+蒲烧鳗鱼
酥香鳕鱼+酥炸鸡排
天妇罗虾+天妇罗虾
天妇罗虾+蒲烧鳗鱼
天妇罗虾+酥炸鸡排
蒲烧鳗鱼+蒲烧鳗鱼"""
PAIR_OPTIONS = tuple(PAIR_TEXT.splitlines())
TOKENS = dict(zip(
    ["厚切猪排", "日式烤肉", "照烧鸡肉", "海味蟹柳", "酥香鳕鱼", "天妇罗虾", "蒲烧鳗鱼", "酥炸鸡排", "咖喱鸡肉", "咖喱牛肉", "番茄牛肉"],
    ["猪排", "烤肉", "照烧鸡肉", "蟹柳", "鳕鱼", "天妇罗虾", "鳗鱼", "鸡排", "咖喱鸡肉", "咖喱牛肉", "番茄牛肉"]))
REPEATED = {"厚切猪排": "香酥厚切猪排饭", "日式烤肉": "秘制喷香烤肉饭", "照烧鸡肉": "经典照烧鸡肉饭", "海味蟹柳": "北海道蟹柳饭", "酥香鳕鱼": "香酥鳕鱼排饭", "天妇罗虾": "天妇罗虾饭", "蒲烧鳗鱼": "鲜切蒲烧鳗鱼饭"}
MAINS = {
    "日式厚切猪排饭": "香酥厚切猪排饭", "秘制喷香烤肉饭": "秘制喷香烤肉饭",
    "经典照烧鸡肉饭": "经典照烧鸡肉饭", "鲜切蒲烧鳗鱼饭": "鲜切蒲烧鳗鱼饭",
    "照烧鸡肉+烤肉双拼饭": "照烧鸡肉+烤肉双拼饭", "猪排+照烧鸡肉双拼饭": "猪排+照烧鸡肉双拼饭",
    "猪排+烤肉双拼饭": "猪排+烤肉双拼饭", "鲜嫩日式肥牛饭": "鲜嫩日式肥牛饭",
}
SNACKS = {"天妇罗蟹柳1枚": "日式天妇罗蟹柳1枚", "日式溏心蛋半个": "日式流心蛋（半个）", "软糯大福1颗": "软糯大福1颗"}
DRINKS = ("可口可乐", "百事可乐", "纯悦纯净水")


def classify_orders(orders):
    """orders是load_reports('订单报表')返回的京东订单表，每行一笔订单。

    使用字段：订单编号、完成时间；保留所有原字段及来源文件（完整列名见初检报告）。
    返回新增订单核对状态：已确认取消/待核验/有完成时间。只排除指定八笔，
    以后新增无完成时间订单仍待核验。原状态不改写；存在日期列时新增原报表日期。
    仅确认预订单3621417008767950的计算日期由9月14日调整到9月15日，
    必须与完成日一致；其他跨日订单不自动调整。源文件不修改。
    """
    result = orders.copy()
    cancelled = result["订单编号"].isin(CONFIRMED_CANCELLED)
    if result.loc[cancelled, "完成时间"].notna().any():
        raise ValueError("已确认取消订单出现完成时间，需重新核验")
    result["订单核对状态"] = "有完成时间"
    result.loc[result["完成时间"].isna(), "订单核对状态"] = "待核验"
    result.loc[cancelled, "订单核对状态"] = "已确认取消"
    if "日期" in result:
        result["原报表日期"] = result["日期"]
    mask = result["订单编号"].eq("3621417008767950")
    if mask.any():
        rows = result.loc[mask]
        if (len(rows) != 1 or pd.Timestamp(rows.iloc[0]["日期"]).normalize() != pd.Timestamp("2026-09-14")
                or pd.Timestamp(rows.iloc[0]["完成时间"]).normalize() != pd.Timestamp("2026-09-15")):
            raise ValueError("京东预订单与确认的日期不符")
        result["日期"] = pd.to_datetime(result["日期"], errors="raise")
        result.loc[mask, "日期"] = pd.Timestamp("2026-09-15")
    return result


def candidate_pair(option, names):
    """option为用户白名单中的双拼字符串；names为标准商品名序列。

    返回一个标准名称(str)，分量对应已由用户确认适用于2026年6至8月。
    重复主料按一份单品饭；未知、不在白名单或多义对应抛ValueError。
    """
    if option not in PAIR_OPTIONS:
        raise ValueError(f"不在京东已提供组合范围：{option}")
    a, b = option.split("+")
    if a == b:
        candidates = [REPEATED[a]] if REPEATED[a] in names else []
    else:
        candidates = pair_candidates(names).get(tuple(sorted([TOKENS[a], TOKENS[b]])), [])
    if len(candidates) != 1:
        raise ValueError(f"无唯一成本候选：{option}")
    return candidates[0]


def build_trial_options(costs, start, end):
    """costs为商品成本表裁剪后的DataFrame，每个标准商品一行，全部字段：
    商品或耗材名称、成本计费单位、食材单位成本、包装耗材单位成本、成本生效日期、成本结束日期。
    start/end为本次订单分析期间首末日(pd.Timestamp)，要求每个引用成本覆盖整个期间。
    返回候选组合表：套餐、可选组合、候选标准商品、食材成本、包装成本、试算合计。
    金额为Decimal；单人餐9种、双人餐36种、双拼58种。分量、配菜和包装已确认。
    保留原函数名及试算字段名以兼容前次核对；这些值是标准成本而非实际耗材。
    """
    if start < pd.Timestamp("2026-06-01") or end > pd.Timestamp("2026-09-30") or start > end:
        raise ValueError("京东套餐规则仅确认适用于2026年6至9月")
    if costs["商品或耗材名称"].isna().any() or costs["商品或耗材名称"].duplicated().any():
        raise ValueError("成本名称缺失或有多个成本版本")
    lookup = costs.set_index("商品或耗材名称")

    def value(name, field):
        row = lookup.loc[name]
        if row["成本计费单位"] != "每份商品":
            raise ValueError(f"成本单位不适用：{name}")
        begin, finish = pd.to_datetime(row["成本生效日期"]), pd.to_datetime(row["成本结束日期"])
        if pd.isna(begin) or begin > start or (pd.notna(finish) and finish < end):
            raise ValueError(f"成本未覆盖分析期间：{name}")
        amount = Decimal(str(row[field]))
        if not amount.is_finite() or amount < 0:
            raise ValueError(f"成本缺失或非法：{name}/{field}")
        return amount.quantize(Decimal("0.0001"))

    def food(name):
        return value(name, "食材单位成本")

    def pack(name):
        return value(name, "包装耗材单位成本")

    rows = []

    def add(category, option, names, f, p):
        rows.append({"套餐": category, "可选组合": option, "候选标准商品": names, "食材成本": f, "包装成本": p, "试算合计": f + p})

    for option in PAIR_OPTIONS:
        name = candidate_pair(option, lookup.index)
        add("单人自选双拼", option, name, food(name), pack(name))
    for kind, main in [("鳗鱼", "鲜切蒲烧鳗鱼饭"), ("猪排", "香酥厚切猪排饭")]:
        base = f"（单人餐）招牌{kind}饭+小串+小吃+饮料"
        for (snack, standard), drink in product(SNACKS.items(), DRINKS):
            add(f"{kind}单人套餐", f"{snack}+{drink}", f"{main}；鸡肉脆骨丸1串；{standard}；{drink}",
                food(main) + food("鸡肉脆骨丸1串") + food(standard) + food(drink),
                pack(base) + pack(standard) + pack(drink))
    for a, b in combinations_with_replacement(MAINS, 2):
        add("超值双人餐", f"{a}；{b}", f"{MAINS[a]}；{MAINS[b]}", food(MAINS[a]) + food(MAINS[b]), pack("【超值自选】双人餐"))
    return pd.DataFrame(rows)


def main():
    orders = classify_orders(load_reports("订单报表"))
    daily = load_reports("门店报表")
    active = orders.loc[orders["订单核对状态"].eq("有完成时间")]
    counts = daily[["日期", "有效订单"]].merge(active.groupby("日期").size().rename("有完成时间订单数"), on="日期", how="outer", validate="one_to_one")
    counts["有完成时间订单数"] = counts["有完成时间订单数"].fillna(0)
    counts["差额"] = counts["有完成时间订单数"] - counts["有效订单"]
    issues = counts.loc[counts["差额"].ne(0)]
    costs = pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="商品成本", header=3).dropna(how="all")
    fields = ["商品或耗材名称", "成本计费单位", "食材单位成本", "包装耗材单位成本", "成本生效日期", "成本结束日期"]
    options = build_trial_options(costs[fields], pd.to_datetime(orders["日期"]).min(), pd.to_datetime(orders["日期"]).max())
    summary = options.groupby("套餐", sort=False).agg(合法组合数=("试算合计", "size"), 试算下限=("试算合计", "min"), 试算上限=("试算合计", "max")).reset_index()
    summary["适用状态"] = "组成、分量及包装已确认；标准成本区间"
    lines = ["# 京东套餐规则与成本试算（规则已确认）", "", "范围：当前已下载2026年6至8月。不是实际选菜，也不是最终经营余额；不取中间值。", "",
             f"订单{len(orders)}笔；已确认取消{orders['订单核对状态'].eq('已确认取消').sum()}笔；有完成时间{len(active)}笔；新增待核验{orders['订单核对状态'].eq('待核验').sum()}笔。日报数量差异{len(issues)}天。", "",
             "已确认：京东不使用外卖主账户余额充值，不做充值加回。日报收入尚未扣门店推广消耗，按补充资料23429767＋门店推广记录另扣一次。", "",
             "## 已确认的核算前提", "",
             "- 下列京东选项与候选标准商品的食材分量、配菜一致；重复双拼如猪排+猪排按一份单品饭而非两份整饭。",
             "- 单人套餐基础包装沿用1.833元，覆盖主食和小串；另加小吃、饮料单位包装。双人套餐基础包装沿用2.768元，覆盖两份主食，按本次菜单无必选小吃或饮料。普通双拼沿用候选商品包装1.628元。",
             "- 菜单及上述分量包装关系适用于6至8月整个分析期间。用户已确认上述前提，不据此扩展至其他日期或新商品。", "",
             "## 已确认规则下的标准成本区间（每份，元）", "", table(summary), "",
             "## 下限和上限组合", ""]
    extrema = []
    for _, group in options.groupby("套餐", sort=False):
        extrema.append(group.loc[group["试算合计"].eq(group["试算合计"].min()) | group["试算合计"].eq(group["试算合计"].max())])
    lines += [table(pd.concat(extrema)), "", "## 全部合法选项及候选成本", "", table(options), "",
              "## 已确认取消订单", "", table(orders.loc[orders["订单核对状态"].eq("已确认取消"), ["日期", "订单编号", "订单核对状态"]]), "",
              "## 日报数量差异", "", table(issues), "",
              "## 新增待核验订单", "", table(orders.loc[orders["订单核对状态"].eq("待核验"), ["日期", "订单编号", "完成时间"]])]
    path = ROOT / "学习输出/京东套餐规则与成本试算.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(summary.to_string(index=False))
    print(f"ACTIVE {len(active)} COUNT_ISSUES {len(issues)}")
    print(path)


if __name__ == "__main__":
    main()
