import pandas as pd

from shop_analytics import order_items


def read_product_mapping(path) -> pd.DataFrame:
    """读取商品名称映射，保留有效日期和套餐标记。"""
    mapping = pd.read_excel(
        path,
        sheet_name="商品名称映射",
        header=3,
        dtype="string",

    ).dropna(how="all")

    required = ["平台商品名称","标准商品名称","自定义商品编码"]
    missing = set(required) - set(mapping.columns)

    if missing:
        raise ValueError(f"商品名称映射缺少字段：{sorted(missing)}")

    for column in required:
        mapping[column] = mapping[column].str.strip()

    invalid = (
        mapping[required].isna()
        | mapping[required].eq("")
    ).any(axis=1) #axis=1表示逐行判罚；axis=0表示按列判断
    # 找出映射关键字段存在空值的记录
    if invalid.any():
        details = mapping.loc[invalid,required]
        raise ValueError(f"映射关键字段存在空值：\n{details}")
    # 多个平台名称对应同一个标准商品：允许，例如历史改名。
    # 同一个平台名称出现多条映射：先提示核验。如果确实是不同生效时间的版本，后续按日期匹配，不能直接删除重复行。
    duplicate = mapping.duplicated("平台商品名称",keep=False)
    if duplicate.any():
        details = mapping.loc[duplicate,required]
        raise ValueError(f"平台名称存在多条映射，需核验：\n{details}")

    return mapping
"""
关联商品名称映射表
商品原文名称：保留平台描述，比如"百事可乐[温度:冰镇]"
名称匹配键：用来查映射表，比如"百事可乐"
标准商品名称：映射表中的统一名称
自定义商品编码：后续关联成本
名称处理方式：记录用了什么规则，比如"饮料温度规则"
名称匹配状态：有没有找到映射，比如"both / left_only"
"""
def match_product_names(
        order_items: pd.DataFrame,
        mapping: pd.DataFrame
) -> pd.DataFrame:
    # 这是字典推导式，作用等同于两个嵌套的for循环
    # { 键表达式: 值表达式 for 变量 in 可迭代对象 ... }
    aliases = {
        f"{drink}[温度:{temperature}]": drink
        for drink in ["百事可乐", "可口可乐", "纯悦纯净水"]
        for temperature in ["冰镇", "常温"]
    }
    # update() 是给已有字典添加对应关系，原来的6种饮料温度规则仍然保留。
    aliases.update({
        "秘制喷香烤肉饭[口味:烤肉汁]": "秘制喷香烤肉饭",
        "鲜嫩日式肥牛饭[口味:肥牛汁]": "鲜嫩日式肥牛饭",
        "酥炸鸡排1块[口味:不要酱汁]": "酥炸鸡排1块",
        "北海道蟹柳饭[口味:不要酱汁]": "北海道蟹柳饭",
        "炸猪排1块[口味:不要酱汁]": "炸猪排1块",
    })
    items = order_items.copy()
    items["名称匹配键"] = items["商品原文名称"]
    items["名称处理方式"] = "保留完整名称"
    # 判断"商品原文名称"是否存在于"平台商品名称"，是返回True,否在就是False
    exact = items["商品原文名称"].isin(mapping["平台商品名称"])
    fallback = ~exact & items["商品原文名称"].isin(aliases)
    # 处理商品原名称类似”百事可乐[温度:冰镇]“这种的情况
    items.loc[fallback, "名称匹配键"] = (
        items.loc[fallback, "商品原文名称"].map(aliases)
    )
    items.loc[fallback, "名称处理方式"] = "饮料温度规则"
    taste = fallback & items["商品原文名称"].str.contains(
        "[口味:",regex=False, na=False #regex=False 表示按普通文本查找,不把方括号当成正则表达式符号
    )
    items.loc[taste, "名称处理方式"] = "口味规则（不调整成本）"


    package_names = {
        "（单人餐）招牌鳗鱼饭+小串+小吃+饮料",
        "（单人餐）招牌猪排饭+小串+小吃+饮料",
        "【超值自选】双人餐",
    }
    # 只处理明确列出的套餐，避免误改已经映射的自选双拼饭
    base_names = items["商品原文名称"].str.split(
        "[", n=1, regex=False
    ).str[0]

    package = (
        ~exact
        & base_names.isin(package_names)
        & items["商品原文名称"].str.contains(
        "[",regex=False, na=False
    )
        & items["商品原文名称"].str.endswith("]", na=False)
    )

    items["套餐选项原文"] = pd.NA
    items.loc[package, "名称匹配键"] = base_names.loc[package]
    items.loc[package, "名称处理方式"] = "套餐名称规则（组件待解析）"
    # .str[1].str[:-1]：取选项内容，去掉最后一个 ]
    items.loc[package,"套餐选项原文"] =(
        items.loc[package,"商品原文名称"]
        .str.split("[", n=1, regex=False)
        .str[1]
        .str[:-1]
    )
    invalid_options = (
        items.loc[package, "套餐选项原文"]
        .fillna("")
        .str.strip()
        .isin(["","]"])
    )
    if invalid_options.any():
        raise ValueError("套餐选项提取异常：内容为空或只剩右括号")
    included_snack = (
            ~exact
            & items["商品原文名称"].eq(
        "招牌梅菜焖肉饭[小吃:天妇罗蟹柳1枚]"
    )
    )
    items.loc[included_snack, "名称匹配键"] = "招牌梅菜焖肉饭"
    items.loc[included_snack, "名称处理方式"] = (
        "用户确认：基础食材成本已含小吃"
    )
    """按完整名称匹配候选商品，暂不核验名称有效期。"""
    matched = items.merge(
        mapping,
        how="left",#左连接，保留所有订单商品记录，匹配不到右边的表也不会丢失
        # left_on、right_on：指定两张表用于关联的字段。
        left_on="名称匹配键",
        right_on="平台商品名称",
        validate="many_to_one",#订单中一个名称可以出现多次，但映射表中该名称只能有一条记录，防止关联后数量、金额被重复计算。
        indicator="名称匹配状态"#新增匹配状态列，both 表示找到对应名称，left_only 表示未找到。
    )

    if len(matched) != len(order_items):
        raise ValueError("名称关联前后商品明细行数不一致")

    return matched
# "小串:鸡肉脆骨丸1串,小吃:天妇罗蟹柳1根,饮料:可口可乐"没有数量和价格这种特殊情况处理
def match_component_names(
        components: pd.DataFrame,
        mapping: pd.DataFrame
)->pd.DataFrame:
    """精确匹配组件名称，保留缺失数量与未匹配记录"""
    matched = components.merge(
        mapping,
        how="left",
        left_on="组件原文名称",
        right_on="平台商品名称",
        validate="many_to_one",
        indicator="组件名称匹配状态"
    )

    if len(matched) != len(components):
        raise ValueError("组件名称关联前后行数不一致")

    return matched

def check_name_dates(data: pd.DataFrame) -> pd.DataFrame:
    """核验候选名称的有效期，保留原始字段。"""
    result = data.copy()

    dates = {}
    for column in ["下单日期", "名称生效日期", "名称失效日期"]:
        values = result[column].astype("string").str.strip()
        values = values.replace("", pd.NA)
        dates[column] = pd.to_datetime(
            values, format="mixed", errors="raise"
        ).dt.normalize()

    ordered = dates["下单日期"]
    start = dates["名称生效日期"]
    end = dates["名称失效日期"]

    matched = result["自定义商品编码"].notna()
    complete = matched & ordered.notna() & start.notna()
    # 日期范围倒置：名称生效日期和名称失效日期都不为空，且名称失效日期小于名称生效日期
    reversed_range = start.notna() & end.notna() & end.lt(start)

    valid = (
        complete
        & ~reversed_range
        & ordered.ge(start)#下单日期 > 名称生效日期
        & (end.isna() | ordered.lt(end))#名称失效日期为空 或者 下单日期 < 名称失效日期
    )

    result["名称有效期检查"] = "待核验：日期不完整"
    result.loc[valid, "名称有效期检查"] = "通过"
    result.loc[
        complete & ordered.lt(start), "名称有效期检查"
    ] = "待核验：下单早于名称生效"
    result.loc[
        complete & end.notna() & ordered.gt(end), "名称有效期检查"
    ] = "待核验：下单晚于名称失效"
    result.loc[
        complete & end.notna() & ordered.eq(end), "名称有效期检查"
    ] = "待核验：下单在失效当天"
    result.loc[reversed_range, "名称有效期检查"] = "待核验：日期范围倒置"
    result.loc[~matched, "名称有效期检查"] = "待核验：名称未匹配"
    return result