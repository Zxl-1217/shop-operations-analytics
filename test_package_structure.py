import pandas as pd
from shop_analytics.order_items import check_package_structure

# 全部是假设数据，不会修改源报表。
parent = pd.DataFrame([{
    "门店编号": "测试门店",
    "订单单号": "测试订单",
    "条目序号": 1,
    "名称匹配键": "（单人餐）招牌猪排饭+小串+小吃+饮料",
}])

normal = pd.DataFrame({
    "组件分组": [
        "主食+小串", "主食+小串", "小吃", "饮料-常温冰镇请备注"
    ],
    "组件原文名称": [
        "香酥厚切猪排饭", "鸡肉脆骨丸1串",
        "日式流心蛋（半个）", "可口可乐"
    ],
    "每份套餐组件数量": [1, 1, 1, 1],
})
normal["门店编号"] = "测试门店"
normal["订单单号"] = "测试订单"
normal["条目序号"] = 1


def verify(label, data, expected, reason=""):
    # result包含："门店编号"、"订单单号"、 "条目序号"、"套餐名称", "结构初检", "问题说明"
    result = check_package_structure(parent, data)
    assert len(result) == 1
    row = result.iloc[0]#获取第一行数据，返回的结果是一个Series
    assert row["结构初检"] == expected, result.to_string()
    assert reason in row["问题说明"], result.to_string()
    print(f"{label}：测试通过")


verify("正常套餐", normal, "通过")

missing_drink = normal.drop(index=3)
verify("缺少饮料", missing_drink, "待核验", "饮料")

wrong_main = normal.copy()
wrong_main.loc[0, "组件原文名称"] = "鲜切蒲烧鳗鱼饭"
verify("主食品种错误", wrong_main, "待核验", "主食或小串名称")

two_rice = normal.drop(index=1).copy()
two_rice.loc[0, "每份套餐组件数量"] = 2
verify("两份主食但没有小串", two_rice, "待核验", "鸡肉脆骨丸1串")

unknown_group = normal.copy()
unknown_group.loc[3, "组件分组"] = "未知分组"
verify("未知分组", unknown_group, "待核验", "存在未识别分组")
# 测试套餐组件
wrong_drink = normal.copy()
wrong_drink.loc[3, "组件原文名称"] = "测试饮料"
verify("不允许的饮料", wrong_drink, "待核验", "饮料")

wrong_snack = normal.copy()
wrong_snack.loc[2, "组件原文名称"] = "炸猪排1块"
verify("猪排套餐不允许的小吃", wrong_snack, "待核验", "小吃")

allowed_curry = normal.copy()
allowed_curry.loc[2, "组件原文名称"] = "咖喱酱1份(单独分装)"
verify("猪排套餐允许加价咖喱酱", allowed_curry, "通过")