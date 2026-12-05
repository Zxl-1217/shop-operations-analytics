"""只读检查美团商品描述，不修改正式映射或成本计算。"""

from collections import Counter
from pathlib import Path
import re
from decimal import Decimal

import pandas as pd


ROOT = Path(__file__).resolve().parent


def split_description(description):
    """仅拆最后一组括号中的份量/选项，保留菜名自带括号。"""
    if not description.endswith(")"):
        return description, "", ""
    depth = 0
    for index in range(len(description) - 1, -1, -1):
        char = description[index]
        depth += (char == ")") - (char == "(")
        if depth == 0:
            options = description[index + 1:-1].split(",")
            if not re.fullmatch(r"\d+(?:人份|块)", options[0]):
                return description, "", ""
            return description[:index], options[0], ",".join(options[1:])
    raise ValueError(f"括号不匹配：{description}")


def inspect():
    files = sorted((ROOT / "源数据报表").glob("*/订单报表/美团外卖/*.csv"))
    records, failures, order_frames = [], [], []
    for path in files:
        data = pd.read_csv(path, encoding="gb18030", dtype=str)
        if not data["门店id"].eq("33128323").all():
            raise ValueError("美团门店编号不符")
        order_frames.append(data)
        for _, row in data.iterrows():
            text = row["商品信息"]
            if not isinstance(text, str):
                failures.append((path.name, row["订单编号"], "空商品信息"))
                continue
            # 只在完整的数量后分割，保留菜名、规格中的斜杠。
            parts = re.split(r"(?<=\d)/", text)
            for part in parts:
                match = re.fullmatch(r"(.+),单价(\d+(?:\.\d+)?)\*数量(\d+)", part)
                if not match:
                    failures.append((path.name, row["订单编号"], part))
                    continue
                name, size, options = split_description(match[1])
                records.append({"日期": row["日期"], "订单编号": row["订单编号"],
                                "订单状态": row["订单状态"], "商品描述": match[1],
                                "商品名称": name, "规格": size, "选项原文": options,
                                "数量": int(match[3]), "单价": match[2], "来源文件": path.name})
    orders = pd.concat(order_frames, ignore_index=True)
    if orders.duplicated(["门店id", "订单编号"]).any():
        raise ValueError("跨文件订单重复，先核实再统计")
    print("FILES", len(files), "ITEMS", len(records), "FAILURES", len(failures))
    print("STATES", Counter(r["订单状态"] for r in records))
    print("FAILURES", failures[:10])
    return pd.DataFrame(records), failures, orders, files


def build_review():
    """生成完整Markdown确认清单；仅供人工确认，不写入正式映射。"""
    items, failures, orders, files = inspect()
    if failures:
        raise ValueError("存在未拆解商品，请先核实")
    mapping = pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="商品名称映射", header=3).dropna(how="all")
    normalize = lambda value: value.replace("（", "(").replace("）", ")").strip()
    standards = {normalize(str(name)): str(name) for name in mapping["标准商品名称"].dropna().unique()}
    totals = items.assign(
        小计=[Decimal(p) * q for p, q in zip(items["单价"], items["数量"])]
    ).groupby("订单编号")["小计"].sum()
    price_differences = sum(
        abs(totals[row["订单编号"]] - Decimal(row["商品原价"])) > Decimal("0.01")
        for _, row in orders.iterrows()
    )
    aliases = {
        "鳗鱼+照烧鸡双拼饭": "鳗鱼+照烧鸡肉双拼饭",
        "天妇罗蟹柳": "日式天妇罗蟹柳1枚", "软糯大福1颗(口味随机哦)": "软糯大福1颗",
        "香浓拉丝芝士1片": "香浓拉丝芝士", "蒲烧鳗鱼&日式猪排双拼饭": "鳗鱼+猪排双拼饭",
        "日式烤肉&蒲烧鳗鱼双拼饭": "鳗鱼+烤肉双拼饭", "照烧鸡肉&蒲烧鳗鱼双拼饭": "鳗鱼+照烧鸡肉双拼饭",
        "照烧鸡肉&日式猪排双拼饭": "猪排+照烧鸡肉双拼饭", "日式烤肉&厚切猪排双拼饭": "猪排+烤肉双拼饭",
        "日式肥牛&蒲烧鳗鱼双拼饭": "鳗鱼+肥牛双拼饭", "日式肥牛&厚切猪排双拼饭": "猪排+肥牛双拼饭",
        "蒲烧鳗鱼&香酥鳕鱼双拼饭": "鳗鱼+鳕鱼双拼饭", "照烧鸡肉&日式烤肉双拼饭": "照烧鸡肉+烤肉双拼饭",
        "番茄牛肉&日式猪排双拼饭": "猪排+番茄牛肉双拼饭", "番茄牛肉&蒲烧鳗鱼双拼饭": "鳗鱼+番茄牛肉双拼饭",
        "蒲烧鳗鱼&嫩香蟹柳双拼饭": "鳗鱼+蟹柳双拼饭",
    }
    lines = ["# 美团商品名称待确认清单", "", "## 范围与边界", "",
             f"读取{len(files)}份订单CSV，{len(orders)}笔订单；状态：{orders['订单状态'].value_counts().to_dict()}。",
             f"共拆出{len(items)}条商品条目，{items['商品描述'].nunique()}种完整描述，{items['商品名称'].nunique()}个基础名称；解析失败0条。",
             "包含已下载的6至8月和9月1至16日订单，不代表9月整月。已取消订单仅用于名称发现，不纳入后续有效订单成本。",
             "次数指条目出现次数，不是销售数量；同名同价条目不会自动合并。价格为报表单价，不是成本或分摊后的实收。",
             f"金额口径待核实：{price_differences}笔订单的描述单价乘数量合计与商品原价相差超过0.01元；本次仅验证文本拆分，不表示金额对账通过。",
             "所有候选均待确认菜品、规格、份量、包装和有效日期；没有自动修改正式映射。",
             "套餐组件数量不能从‘1人份’推断；缺少具体选菜的套餐必须补资料。", "",
             "## 基础名称与候选", "",
             "|编号|美团基础名称|条目数|候选标准商品/处理方式|需确认|", "|---|---|---:|---|---|"]
    for index, (name, group) in enumerate(items.groupby("商品名称", sort=True), 1):
        candidate = standards.get(normalize(name), aliases.get(name, "暂无候选"))
        note = "同菜同份量同包装？选项是否改变成本？"
        if "超级自选双拼" in name:
            candidate, note = "按两项选菜组合匹配，不能只按基础名", "选择顺序是否等价？重复选同一种如何计量？"
        elif "双人餐" in name or "小串+小吃+饮料" in name:
            note = "套餐组成、选菜数量、包装需独立确认"
            if group["选项原文"].eq("").any():
                note += "；存在缺失选菜记录，不自动补组件"
        elif name == "招牌梅菜焖肉饭":
            note = "溏心蛋半个是否包含在原有食材和包装成本中？"
        lines.append(f"|M{index:03}|{name}|{len(group)}|{candidate}|{note}|")
    lines += ["", "## 全部拆分后的描述", "", "每种完整描述保留一条代表订单。份量词如1人份不是购买数量。", "",
              "|美团完整描述|基础名|规格|选项原文|条目次数|购买数量取值|报表单价取值|样例订单|样例来源文件|", "|---|---|---|---|---:|---|---|---|---|"]
    for desc, group in items.groupby("商品描述", sort=True):
        first = group.iloc[0]
        prices = ", ".join(sorted(group["单价"].unique(), key=Decimal))
        quantities = ", ".join(map(str, sorted(group["数量"].unique())))
        values = [desc, first["商品名称"], first["规格"], first["选项原文"] or "未提供", str(len(group)), quantities, prices, first["订单编号"], first["来源文件"]]
        lines.append("|" + "|".join(str(v).replace("|", "\\|") for v in values) + "|")
    lines += ["", "## 原始来源文件", ""] + [f"- {p.relative_to(ROOT)}" for p in files]
    lines += ["- 补充资料.xlsx / 商品名称映射（第4行表头，仅用于候选对照）", ""]
    output = ROOT / "学习输出" / "美团商品名称待确认清单.md"
    output.parent.mkdir(exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    print("REVIEW", output)
    print("DESCRIPTIONS", items["商品描述"].nunique(), "BASE_NAMES", items["商品名称"].nunique())
    print("DATE", orders["日期"].min(), orders["日期"].max())
    print("NO_OPTIONS_PACKAGES", items.loc[items["商品名称"].str.contains("双人餐|小串\\+小吃\\+饮料") & items["选项原文"].eq(""), "商品名称"].value_counts().to_dict())


if __name__ == "__main__":
    build_review()
