from decimal import Decimal

from shop_analytics.order_items import parse_item, parse_order_items
from shop_analytics.order_items import parse_package_options

"""用于数量测试"""

options = "自选主食2份:香酥厚切猪排饭_1,自选主食2份:鲜切蒲烧鳗鱼饭_1,自选小吃:软糯大福1颗（口味随机哦）_1"
components = parse_package_options(options)
assert len(components) == 3
assert components[0]["组件原文名称"] == "香酥厚切猪排饭"
assert components[0]["每份套餐组件数量"] == 1
assert components[1]["每份套餐组件数量"] == 1
assert components[2]["组件原文名称"] == "软糯大福1颗（口味随机哦）"

legacy = parse_package_options("小串:鸡肉脆骨丸1串,饮料:可口可乐")
assert len(legacy) == 2
assert legacy[0]["每份套餐组件数量"] is None
assert legacy[0]["数量核验状态"] == "缺少数量"

for component in components:
    print(component)
print("套餐组件解析检查通过")


item = parse_item("人气双拼·鳗鱼+鸡排饭_1*30.0")
# assert表示结果必须符合这个条件，不符合就会报错，帮助我们在批量计算前发现问题
assert item["商品原文名称"] == "人气双拼·鳗鱼+鸡排饭"
assert item["数量"] == 1
assert item["报表小计"] == Decimal("30.0")
print(item)

item = parse_item("日式流心蛋（半个）_2*3.0")
assert item["数量"] == 2
assert item["报表小计"] == Decimal("6.0")
print(item)

print("单商品解析检查通过")

text = "鸡肉脆骨丸1串_1*5.8+鳗鱼+照烧鸡双拼饭_2*31.0"
items = parse_order_items(text)

assert len(items) == 2
assert items[1]["商品原文名称"] == "鳗鱼+照烧鸡双拼饭"
assert sum(item["数量"] for item in items) == 3
assert sum(item["报表小计"] for item in items) == Decimal("67.8")

# 构造“套餐+单品”案例，测试套餐括号中的加号不会被拆开
# text1 = "双人餐[主食:鳗鱼+烤肉双拼饭_1,主食:猪排饭_1]_2*57.0+可口可乐_1*3.0"
text = "日式天妇罗蟹柳1枚_1*3.0+鲜切蒲烧鳗鱼饭[口味:鳗鱼汁]_2*30.85"
items = parse_order_items(text)

assert len(items) == 2
assert items[0]["数量"] == 1
assert items[1]["商品原文名称"].endswith("]")
assert items[0]["商品原文名称"] == "日式天妇罗蟹柳1枚"

print("多商品与套餐顶层拆分检查通过")