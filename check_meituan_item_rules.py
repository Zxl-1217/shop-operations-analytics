"""生成美团商品规则例外清单；不写入正式映射和经营余额。"""

from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pandas as pd

from inspect_meituan_items import inspect
from check_meituan_package_bounds import BOUNDS, verify_cost_snapshot
from shop_analytics.meituan_exclusions import exclusion_reasons

ROOT = Path(__file__).resolve().parent
# 用户确认同分量、同配菜、同包装；键排序以兼容选择顺序互换。
CONFIRMED_PAIRS = {
    tuple(sorted(["猪排", "咖喱土豆"])): "咖喱猪排饭",
    tuple(sorted(["烤肉", "咖喱土豆"])): "咖喱烤肉饭",
    tuple(sorted(["鳗鱼", "咖喱土豆"])): "咖喱鳗鱼饭",
}
CHOICES = {
    "蒲烧鳗鱼": "鳗鱼", "厚切猪排": "猪排", "日式烤肉": "烤肉",
    "照烧鸡肉": "照烧鸡肉", "酥香鳕鱼": "鳕鱼", "酥炸鸡排": "鸡排",
    "咖喱鸡肉": "咖喱鸡肉", "咖喱牛肉": "咖喱牛肉", "咖喱土豆": "咖喱土豆",
    "天妇罗虾": "天妇罗虾", "海味蟹柳": "蟹柳", "番茄牛肉": "番茄牛肉",
}
SINGLES = {
    "鳗鱼": "鲜切蒲烧鳗鱼饭", "猪排": "香酥厚切猪排饭", "烤肉": "秘制喷香烤肉饭",
    "照烧鸡肉": "经典照烧鸡肉饭", "鳕鱼": "香酥鳕鱼排饭", "鸡排": "黄金酥炸鸡排饭",
    "咖喱鸡肉": "咖喱鸡肉饭", "咖喱牛肉": "椰香咖喱牛肉饭", "咖喱土豆": "浓郁咖喱土豆饭",
    "天妇罗虾": "天妇罗虾饭", "蟹柳": "北海道蟹柳饭", "番茄牛肉": "浓郁番茄牛肉饭",
}


def pair_candidates(standards):
    """输入标准商品名称列表，返回排序后的双拼词组到候选标准名称列表的字典。"""
    result = defaultdict(list)
    for name in standards:
        base = name.removesuffix("双拼饭").removesuffix("饭")
        parts = base.split("+")
        if len(parts) == 2:
            result[tuple(sorted(parts))].append(name)
    return result


def resolve_double(options, candidates):
    """输入两项逗号分隔选项原文和pair_candidates返回字典；返回候选名称及问题。"""
    parts = options.split(",")
    if len(parts) != 2 or any(p not in CHOICES for p in parts):
        return "", "双拼选项数量或名称未识别"
    a, b = (CHOICES[p] for p in parts)
    if a == b:
        return SINGLES[a], ""
    key = tuple(sorted([a, b]))
    if key in CONFIRMED_PAIRS:
        return CONFIRMED_PAIRS[key], ""
    names = candidates.get(key, [])
    if len(names) != 1:
        return " / ".join(names), "双拼无唯一标准名称，需要指定对应商品" 
    return names[0], ""


def main(write_report=True):
    """读取并核对商品。write_report=False仅返回(result, orders)，不生成报告。

    result每行一个已完成商品条目，保留inspect的日期、订单编号、订单状态、
    商品描述、商品名称、规格、选项原文、数量、单价、来源文件，增加条目序号、
    候选标准商品、核对状态、问题、条目标准成本。orders保留源订单表所有字段。
    """
    verify_cost_snapshot()
    items, failures, orders, _ = inspect()
    if failures:
        raise ValueError("商品拆分存在失败，停止生成清单")
    confirmations = pd.read_excel(ROOT / "学习输出/美团商品名称确认结果.xlsx")
    if confirmations["美团基础名称"].duplicated().any():
        raise ValueError("确认表名称重复")
    confirmations = confirmations.set_index("美团基础名称")
    costs = pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="商品成本", header=3).dropna(how="all")
    if costs["商品或耗材名称"].duplicated().any():
        raise ValueError("成本有多个版本，需先核验")
    costs = costs.set_index("商品或耗材名称")
    pairs = pair_candidates(costs.index)
    items["条目序号"] = items.groupby("订单编号", sort=False).cumcount() + 1
    items = items.loc[items["订单状态"].eq("已完成") & exclusion_reasons(items).eq("")].copy()
    results = []
    snack_alias = {"天妇罗蟹柳1个": "日式天妇罗蟹柳1枚", "溏心蛋半个": "日式流心蛋（半个）",
                   "软糯大福1个": "软糯大福1颗", "日式和风豆皮1片": "日式和风豆皮1片"}
    snack_alias.update({"天妇罗蟹柳1枚": "日式天妇罗蟹柳1枚", "软糯大福1颗": "软糯大福1颗",
                        "日式流心蛋(半个)": "日式流心蛋（半个）",
                        "日式章鱼小丸子2颗": "日式章鱼小丸子1颗", "香酥鳕鱼排2块": "香酥鳕鱼排1块",
                        "酥脆天妇罗虾2只": "酥脆天妇罗虾1只", "咖喱酱1份": "咖喱酱1份(单独分装)",
                        "酥炸鸡排1块": "酥炸鸡排1块", "炸猪排1块": "炸猪排1块",
                        "秘制辣椒酱": "秘制辣椒酱（单独分装）"})
    snack_quantities = {"日式章鱼小丸子2颗": 2, "香酥鳕鱼排2块": 2, "酥脆天妇罗虾2只": 2}
    drinks = {"百事可乐", "可口可乐", "纯悦纯净水"}

    def amount(name, date, packaging=True, food=True):
        if name not in costs.index:
            raise ValueError(f"无成本记录：{name}")
        row = costs.loc[name]
        if row["成本计费单位"] != "每份商品":
            raise ValueError(f"成本计费单位不适用：{name}")
        if pd.isna(row["成本生效日期"]) or date < pd.Timestamp(row["成本生效日期"]):
            raise ValueError(f"成本未生效：{name}")
        if pd.notna(row["成本结束日期"]) and date > pd.Timestamp(row["成本结束日期"]):
            raise ValueError(f"成本已失效：{name}")
        total = Decimal(0)
        for enabled, field in [(food, "食材单位成本"), (packaging, "包装耗材单位成本")]:
            if enabled:
                value = Decimal(str(row[field]))
                if not value.is_finite() or value < 0:
                    raise ValueError(f"成本无效：{name}/{field}")
                total += value
        return total

    for _, item in items.iterrows():
        name, options = item["商品名称"], item["选项原文"]
        date = pd.to_datetime(item["日期"], format="%Y%m%d")
        standard, issue, status, total = "", "", "明细标准成本可计算", None
        try:
            if item["数量"] <= 0:
                raise ValueError("购买数量无效")
            if name in BOUNDS and not options:
                status = "缺选菜，保留已确认区间"
                standard = BOUNDS[name][0]
            elif name in ["【单人餐】超级自选双拼", "【店家主推?】超级自选双拼"]:
                standard, issue = resolve_double(options, pairs)
                if not issue:
                    total = amount(standard, date)
            elif name == "(单人餐)招牌猪排饭+小串+小吃+饮料":
                standard = "（单人餐）招牌猪排饭+小串+小吃+饮料"
                selected = options.split(",")
                if len(selected) != 3 or selected[0] != "鸡肉脆骨丸1串" or selected[1] not in snack_alias or selected[2] not in drinks:
                    issue = "猪排套餐选项未覆盖，需确认组成与数量"
                else:
                    total = (amount("香酥厚切猪排饭", date, packaging=False)
                             + amount("鸡肉脆骨丸1串", date, packaging=False)
                             + amount(standard, date, food=False)
                             + amount(snack_alias[selected[1]], date) * snack_quantities.get(selected[1], 1)
                             + amount(selected[2], date))
            elif name in confirmations.index:
                confirmed = confirmations.loc[name]
                if pd.isna(confirmed["核查结果"]):
                    issue = "名称对应关系未确认"
                else:
                    standard = confirmed["候选标准商品/处理方式"]
                    allowed = {"", "猪排汁", "沙拉酱", "不要酱汁"}
                    if standard in drinks:
                        allowed = {"", "常温", "冰镇"}
                    elif standard == "招牌梅菜焖肉饭":
                        allowed = {"溏心蛋半个"}
                    if options not in allowed:
                        issue = "规格选项未覆盖，不能直接忽略"
                    else:
                        total = amount(standard, date)
            else:
                issue = "基础名称不在确认清单"
        except ValueError as error:
            issue = str(error)
        if issue:
            status = "待确认"
        results.append({**item.to_dict(), "候选标准商品": standard, "核对状态": status,
                        "问题": issue, "条目标准成本": total * int(item["数量"]) if total is not None and not issue else None})
    result = pd.DataFrame(results)
    if not write_report:
        return result, orders
    problems = result.loc[result["核对状态"].eq("待确认")]
    print(result["核对状态"].value_counts().to_string())
    print(problems.groupby(["商品描述", "候选标准商品", "问题"], dropna=False).size().to_string())
    dates = pd.to_datetime(items["日期"], format="%Y%m%d")
    lines = ["# 美团未匹配商品或待确认规则", "",
             f"范围：已下载{dates.min():%Y-%m-%d}至{dates.max():%Y-%m-%d}的已完成订单；排除已取消及七笔确认未出餐订单。",
             "本次是独立规则核对及标准成本试算，不是订单金额对账通过，不写入正式映射或月度余额。",
             "同选项顺序互换等价；同一种重复选择按一份对应单品饭匹配。确认表已确认的普通商品份量与包装沿用现有成本。",
             "含明确选项的猪排套餐按固定猪排饭、小串及已识别小吃饮料各1份计算；基础包装覆盖主食与小串。",
             "空选项鳗鱼/双人套餐沿用已确认区间，不再次要求补无法下载的选菜。9月非整月。", "",
             "## 核对汇总", "", "```text", result["核对状态"].value_counts().to_string(), "```", "",
             "## 需要确认的例外", "", "|编号|商品描述|候选标准商品|条目数|问题|代表订单|来源文件|", "|---|---|---|---:|---|---|---|"]
    if problems.empty:
        lines += ["本次未发现名称或成本规则例外。"]
    for i, ((desc, candidate, issue), group) in enumerate(problems.groupby(["商品描述", "候选标准商品", "问题"], dropna=False), 1):
        sample = group.iloc[0]
        lines.append(f"|Q{i:02}|{desc}|{candidate}|{len(group)}|{issue}|{sample['订单编号']}|{sample['来源文件']}|")
    lines += ["", "## 后续仍需技术核对", "",
              "- 商品描述金额与商品原价口径、每日有效订单数量、退款及报表日期覆盖尚未完成对账；不需要用户重复确认名称。",
              "- 平台名称生效日期尚未单独录入；本步骤使用确认关系与成本日期，不借用淘宝名称有效期作为美团依据。",
              "", "## 全部条目追溯", "", "|订单编号|条目序号|商品描述|标准商品或类别|状态|条目标准成本|问题|", "|---|---:|---|---|---|---:|---|"]
    for row in results:
        fields = [row['订单编号'],row['条目序号'],row['商品描述'],row['候选标准商品'],row['核对状态'],row['条目标准成本'] if row['条目标准成本'] is not None else '未填单值',row['问题']]
        lines.append('|'+'|'.join(str(v).replace('|','\\|') for v in fields)+'|')
    path = ROOT / "学习输出/美团未匹配商品或待确认规则.md"
    path.write_text('\n'.join(lines), encoding='utf-8')
    print(path)
    return result, orders


if __name__ == '__main__':
    main()
