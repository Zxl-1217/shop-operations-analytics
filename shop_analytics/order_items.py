from decimal import Decimal, InvalidOperation
import re
import pandas as pd
"""把一整笔订单的商字符串拆成多个顶层商品，不能误拆商品名字里的+"""
def parse_order_items(text: str) -> list[dict]:
    """拆分整笔订单的顶层商品，保留套餐内部描述。"""
    # str = "【单人餐】超级自选双拼饭[自选A:咖喱牛肉,自选B:照烧鸡肉]_1*33.9+日式流心蛋（半个）_2*3.0+鸡肉脆骨丸1颗_2*2.0+日式天妇罗蟹柳1枚_2*3.0"
    if not isinstance(text, str) or not text.strip():
        raise ValueError("订单商品信息不能为空")

    text = text.strip()#给商品信息首尾去空格
    parts = []
    start = 0
    depth = 0
    # 拆分商品信息，将多个商品存储到parts列表中
    # ["双人餐[主食:鳗鱼+烤肉双拼饭_1,主食:猪排饭_1]_2*57.0","照烧鸡肉&蒲烧鳗鱼双拼饭_1*32.8+鸡肉脆骨丸1颗_1*2.0"]

    for index, char in enumerate(text):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth < 0:
                raise ValueError(f"商品信息括号不匹配：{text}")
        elif char == "+" and depth == 0:
            fragment = text[start:index]
            # ?:表示正则匹配到的括号中的内容不会被缓存
            if re.search(r"_\d+\*\d+(?:\.\d+)?$",fragment):
                parts.append(fragment)
                start = index + 1

    if depth != 0:
        raise ValueError(f"商品信息括号不匹配：{text}")

    parts.append(text[start:])
    return [parse_item(part) for part in parts]

"""从一个商品条目中提取名称、数量、单价，并计算小计"""
def parse_item(text: str) -> dict:
    """解析一个商品条目，暂不拆解套餐内部选项。"""
    # text = "鳗鱼+猪排双拼饭_1*29.66"拆解成后：商品原文名称="鳗鱼+猪排双拼饭",数量=1,报表单价=29.66,报表小计=29.66
    if not isinstance(text, str) or not text.strip():
        raise ValueError("商品条目不能为空")
    text = text.strip()

    try:
        # 从右边分割一次，保留名称及规格中的下划线
        # rsplit("_", 1)：从右侧寻找下划线，最多切一次，将商品描述与数量价格分开。
        name, quantity_price = text.rsplit("_",1)
        quantity_text, price_text = quantity_price.split("*")

        if not quantity_text.isdecimal():
            raise ValueError("数量必须是正整数")

        quantity = int(quantity_text)
        # Decimal：按十进制处理金额，减少二进制浮点计算带来的精度问题；因此从价格字符串直接创建它。
        price = Decimal(price_text)

        if not name.strip() or quantity <= 0:
            raise ValueError("商品名为空或数量无效")
        if not price.is_finite() or price < 0:
            raise ValueError("报表单价无效")

    except (ValueError, InvalidOperation) as error:
        raise ValueError(f"无法解析商品条目：{text}") from error

    return {
        "商品原文名称":name.strip(),
        "数量":quantity,
        "报表单价":price,
        "报表小计":quantity*price,
    }

def build_order_items(orders: pd.DataFrame) -> pd.DataFrame:
    """展开完结订单，并核对每笔订单的商品数量和。"""
    required = ["门店编号", "订单单号", "订单状态", "下单日期",
                "商品信息", "商品数", "菜品原价", "来源文件"]
    missing = set(required) - set(orders.columns)
    if missing:
        raise ValueError(f"订单缺少字段：{sorted(missing)}")
    if orders.duplicated(["门店编号", "订单单号"]).any():
        raise ValueError("输入存在重复订单")
    completed = orders.loc[orders["订单状态"] == "订单完结"]

    records = []
    # for _, order in ...是python元组解包等价于for index, row in ...
    # _接收“行索引”，_不是python的特殊语法，只是一个约定俗称的变量名，表示这个值我拿到了，但我不关心，不想给他起名字
    # order是一个Series，代表当前这一行，它的索引是原来DataFrame的列名
    for _, order in completed.iterrows():
        order_id = order["订单单号"]
        try:
            items = parse_order_items(order["商品信息"])
            expected_qty = Decimal(str(order["商品数"]))
            expected_amount = Decimal(str(order["菜品原价"]))
            if not expected_qty.is_finite() or not expected_amount.is_finite():
                raise ValueError("商品数或菜品原价缺失、无效")

            actual_qty = sum(item["数量"] for item in items)
            actual_amount = sum((item["报表小计"] for item in items), Decimal("0"))

            if actual_qty != expected_qty:
                raise ValueError(f"数量不一致：{actual_qty} 对 {expected_qty}")
            if abs(actual_amount - expected_amount) > Decimal("0.01"):
                raise ValueError(f"原价不一致：{actual_amount} 对 {expected_amount}")
        except (ValueError, InvalidOperation  ) as error:
            raise ValueError(f"订单{order_id}解析核对失败：{error}") from error
        # 给同一订单的商品条目编号
        for item_no, item in enumerate(items, start=1):
            records.append(
                {
                    "门店编号": order["门店编号"],
                    "订单单号": order_id,
                    "下单日期": order["下单日期"],
                    "条目序号": item_no,
                    **item,#**item 将已有商品字典的字段展开到新字典中：商品原文名称、数量、报表单价、报表小计
                    "来源文件": order["来源文件"],
                }
            )
    columns = ["门店编号", "订单单号", "下单日期", "条目序号",
               "商品原文名称", "数量", "报表单价", "报表小计", "来源文件"]
    return pd.DataFrame(records, columns=columns)

"""
对套餐内详情进行拆解
解析分组、组件名称和数量->生成组件行，计算实际数量
例如买了2份套餐，每份有1串鸡肉脆骨丸：
组件分组：主食+小串
组件原文名称：鸡肉脆骨丸1串
套餐购买数量：2
每份套餐组件数量：1
组件实际数量：2
"""
def parse_package_options(text: str) -> list[dict]:
    """解析当前已知的逗号分隔格式，缺失数量保留待核验。"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("套餐选项不能为空")

    if "[" in text or "]" in text:
        raise ValueError(f"暂时不支持嵌套选项：{text}")

    components = []
    for raw in text.split(","):
        group, separator, detail = raw.strip().partition(":")#partition(":") 只按第一个冒号分开
        group, detail = group.strip(), detail.strip()
        if not separator or not group or not detail:
            raise ValueError(f"套餐组件格式异常：{text}")

        quantity = None
        name = detail
        if "_" in detail:
            name, quantity_text = detail.rsplit("_",1)#rsplit("_", 1) 从右边拆出数量
            name, quantity_text = name.strip(), quantity_text.strip()
            if not quantity_text.isdecimal() or int(quantity_text) <= 0:
                raise ValueError(f"套餐组件数量异常：{raw}")
            quantity = int(quantity_text)
            if not name:
                raise ValueError(f"套餐组件名称为空：{raw}")

        components.append({
            "组件原文": raw.strip(),
            "组件分组": group,
            "组件原文名称": name,
            "每份套餐组件数量": quantity,
            "数量核验状态": "数量明确" if quantity is not None else "缺少数量",
            })
    return components

# （单人餐）招牌猪排饭+小串+小吃+饮料[小串:鸡肉脆骨丸1串,小吃:天妇罗蟹柳1根,饮料:可口可乐]这种特殊情况解析处理
"""处理已经确认的历史例外"""
def resolve_package_options(row) -> tuple[str, str]:
    """返回用于解析的选项，以及修正依据。"""
    original = row["套餐选项原文"]
    if str(row["订单单号"]) == "8072676211004716464":
        expected = "主食+小串:香酥厚切猪排饭_2,主食+小串:鸡肉脆骨丸1串_2,小吃:日式天妇罗蟹柳1枚_1,小吃:酥脆天妇罗虾1只_1,饮料-常温冰镇请备注:百事可乐_2"
        if (str(row["门店编号"]) != "1340420983" or row["下单日期"] != pd.Timestamp("2026-09-18")
                or row["条目序号"] not in [2, 4] or row["数量"] != 1 or original != expected):
            raise ValueError("9月18日确认的两份套餐原始记录已变化")
        # 用户仅确认整单合计；此处分配用于成本记账，不推断每份实际选菜。
        snack = "日式天妇罗蟹柳1枚" if row["条目序号"] == 2 else "酥脆天妇罗虾1只"
        corrected = ("主食+小串:香酥厚切猪排饭_1,主食+小串:鸡肉脆骨丸1串_1,"
                     f"小吃:{snack}_1,饮料-常温冰镇请备注:百事可乐_1")
        return corrected, "用户确认两份套餐合计；分配仅作成本记账，非逐份选菜事实；原文保留"
    target = (
            str(row["门店编号"]) == "1340420983"
            and str(row["订单单号"]) == "8077370344147497393"
            and row["条目序号"] == 1
            and row["下单日期"] == pd.Timestamp("2026-06-25")
    )
    if not target:
        return original, "原报表"

    expected = "小串:鸡肉脆骨丸1串,小吃:天妇罗蟹柳1根,饮料:可口可乐"
    if original != expected:
        raise ValueError("历史套餐原文已变化，请重新核验修正规则")
    # 以下写法是利用了 Python 的相邻字符串字面量自动拼接，括号允许代码换行，但不会向字符串里添加换行或空格
    corrected = (
        "主食+小串:香酥厚切猪排饭_1,"
        "主食+小串:鸡肉脆骨丸1串_1,"
        "小吃:日式天妇罗蟹柳1枚_1,"
        "饮料-常温冰镇请备注:可口可乐_1"
    )
    # corrected = "主食+小串:香酥厚切猪排饭_1,主食+小串:鸡肉脆骨丸1串_1,小吃:日式天妇罗蟹柳1枚_1,饮料-常温冰镇请备注:可口可乐_1"


    return corrected, "用户确认：6月25日猪排套餐补齐主食、数量及蟹柳名称"

"""

"""
def build_package_components(matched_items: pd.DataFrame) -> pd.DataFrame:
    """展开已提取选项的套餐，尚未核验必选组件是否齐全。"""
    keys = ["门店编号", "订单单号", "条目序号"]
    if matched_items.duplicated(keys).any():
        raise ValueError("商品条目重复，不能展开套餐")

    packages = matched_items.loc[
        matched_items["套餐选项原文"].notna()
    ]
    confirmed = packages.loc[packages["订单单号"].astype(str).eq("8072676211004716464")]
    if not confirmed.empty and (len(confirmed) != 2 or set(confirmed["条目序号"]) != {2, 4}):
        raise ValueError("9月18日两份确认套餐必须同时完整存在")
    records = []
    context = keys + ["下单日期", "商品原文名称", "来源文件","套餐选项原文"]
    for _, row in packages.iterrows():
        try:
            options, basis = resolve_package_options(row)
            components = parse_package_options(options)
        except ValueError as error:
            raise ValueError(
                f"订单{row['订单单号']}条目{row['条目序号']}: {error}"
            ) from error
        for number, component in enumerate(components, start=1):
            quantity = component["每份套餐组件数量"]
            records.append({
                **{column: row[column] for column in context},
                "组件序号": number,
                "套餐购买数量": row["数量"],
                **component,
                "组件解析文本": options,
                "组件解析依据": basis,
                "组件实际数量":(
                    row["数量"] * quantity if quantity is not None else None
                )
            })

    columns = context + [
        "组件序号", "套餐购买数量", "组件原文", "组件分组",
        "组件原文名称", "每份套餐组件数量", "数量核验状态",
        "组件解析文本","组件解析依据","组件实际数量"
    ]
    result = pd.DataFrame(records, columns=columns)
    for column in ["每份套餐组件数量","组件实际数量"]:
        result[column] = result[column].astype("Int64")
    return result

def check_package_structure(items, components) -> pd.DataFrame:
    """初检分组数量；暂不验证具体菜品是否符合套餐规则。"""
    single = {"主食+小串": 2, "小吃": 1, "饮料-常温冰镇请备注": 1}
    rules = {
        "（单人餐）招牌鳗鱼饭+小串+小吃+饮料": single,
        "（单人餐）招牌猪排饭+小串+小吃+饮料": single,
        "【超值自选】双人餐": {"自选主食2份": 2},
    }
    required_mains = {
        "（单人餐）招牌鳗鱼饭+小串+小吃+饮料": "鲜切蒲烧鳗鱼饭",
        "（单人餐）招牌猪排饭+小串+小吃+饮料": "香酥厚切猪排饭",
    }
    keys = ["门店编号", "订单单号", "条目序号"]
    parents = items.loc[items["名称匹配键"].isin(rules)]
    rows = []

    for _, parent in parents.iterrows():
        mask = components[keys].eq(parent[keys]).all(axis=1)#axis=1表示横向检查每一行，这一行的比较结果必须全部为True才返回True
        children = components.loc[mask]
        name = parent["名称匹配键"]
        expected = rules[name]
        allowed = set(expected)
        if name == "【超值自选】双人餐":
            allowed.add("自选小吃")

        problems = []
        quantities = children["每份套餐组件数量"]
        if quantities.isna().any() or quantities.le(0).any():
            problems.append("组件数量缺失或非正数")

        totals = children.groupby("组件分组")[
            "每份套餐组件数量"
        ].sum(min_count=1)

        for group, required in expected.items():
            actual = totals.get(group, 0)
            if pd.isna(actual) or actual != required:
                problems.append(f"{group}应为{required}，实际{actual}")

        if not set(children["组件分组"]).issubset(allowed):
            problems.append("存在未识别分组")

        if name in required_mains:
            main_rows = children.loc[
                children["组件分组"] == "主食+小串"
                ]
            expected_items = {
                required_mains[name]: 1,
                "鸡肉脆骨丸1串": 1,
            }
            actual_items = main_rows.groupby("组件原文名称")[
                "每份套餐组件数量"
            ].sum(min_count=1)

            if set(actual_items.index) != set(expected_items):
                problems.append("主食或小串名称不符合套餐规则")

            for item_name, required_qty in expected_items.items():
                actual_qty = actual_items.get(item_name, 0)
                if pd.isna(actual_qty) or actual_qty != required_qty:
                    problems.append(
                        f"{item_name}应为{required_qty}份，实际{actual_qty}"
                    )

        if name in required_mains:
            common_snacks = {
                "软糯大福1颗（口味随机哦）",
                "日式流心蛋（半个）",
                "日式天妇罗蟹柳1枚",
                "日式和风豆皮1片",
                "酥脆天妇罗虾1只",
                "秘制辣椒酱（单独分装）",
            }
            if required_mains[name] == "鲜切蒲烧鳗鱼饭":
                # | 是集合的并集，把通用小吃和该套餐特有的小吃合起来
                allowed_snacks = common_snacks | {
                    "炸猪排1块", "酥炸鸡排1块"
                }
            else:
                allowed_snacks = common_snacks | {
                    "咖喱酱1份（单独分装）",
                    "咖喱酱1份(单独分装)",
                }

            option_rules = {
                "小吃": allowed_snacks,
                "饮料-常温冰镇请备注": {
                    "纯悦纯净水", "百事可乐", "可口可乐"
                },
            }
            for group, allowed_names in option_rules.items():
                selected_names = children.loc[
                    children["组件分组"] == group, "组件原文名称"
                ]
                invalid = selected_names.loc[
                    ~selected_names.isin(allowed_names)
                ]
                if not invalid.empty:
                    problems.append(
                        f"{group}存在不允许或未识别的商品："
                        f"{invalid.tolist()}"
                    )
        rows.append({
            # {key: parent[key] for key in keys}是字典推导式
            # keys =["门店编号", "订单单号", "条目序号"]
            # ** 把这个字典展开到外层字典
            # 把当前套餐的门店编号、订单号和条目序号，复制到检查结果中，方便追溯是哪一个套餐出了问题。
            # **{...} 不能单独作为一条语句执行；这里必须放在外层字典中。另外，如果展开后出现同名键，后面的值会覆盖前面的值。
            **{key: parent[key] for key in keys},
            "套餐名称": name,
            "结构初检":"待核验" if problems else "通过",
            "问题说明": "；".join(problems),
        })


    return pd.DataFrame(rows, columns=keys + [
        "套餐名称", "结构初检", "问题说明"
    ])


