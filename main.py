from ipaddress import summarize_address_range

from shop_analytics.config import SOURCE_DIR,SUPPLEMENT_FILE
from shop_analytics.store import load_store_daily
from shop_analytics.store import summarize_store_monthly
from shop_analytics.expenses import read_promotion_daily,merge_promotion
from shop_analytics.orders import read_orders,load_orders
from shop_analytics.reconciliation import reconcile_orders
from shop_analytics.order_items import build_order_items,build_package_components
from shop_analytics.products import read_product_mapping, match_product_names,match_component_names,check_name_dates
from shop_analytics.order_items import  check_package_structure
from shop_analytics.costs import read_product_costs,attach_product_costs,calculate_regular_costs, calculate_component_food_costs,summarize_package_food_costs
from shop_analytics.costs import calculate_package_base_packaging,calculate_extra_packaging
from shop_analytics.costs import combine_package_costs,combine_item_costs,summarize_order_costs
from shop_analytics.costs import build_daily_costs,calculate_daily_balance, summarize_monthly_balance
from shop_analytics.config import OUTPUT_DIR
import json
from shop_analytics.snapshots import input_signature, file_hash

signature_before = input_signature()#要在读取报表前执行所以放在最前面
def main():
    if not SOURCE_DIR.is_dir():
        raise FileNotFoundError(f"源数据目录不存在：{SOURCE_DIR}")

    # 当前阶段只查找门店日表，避免混入商品日表及汇总报表
    # glob 模块是 Python 标准库的一部分，用于查找符合特定模式的文件和目录，并返回匹配结果列表或迭代器
    # glob常用通配符：* ** ? []
    report_files = sorted(SOURCE_DIR.glob("2026-*/门店报表/*按天.xlsx"))

    if not report_files:
        raise FileNotFoundError("没有找到门店按天报表")

    print(f"找到{len(report_files)}份门店日表：")

    # for path in report_files:
    #     print(path.relative_to(SOURCE_DIR))
    # for path in report_files:
    #     daily = read_store_daily(path)
    #
    #     print(f"\n文件：{path.name}")
    #     print(f"数据行数：{len(daily)}")
    #     print(f"有效订单：{daily['有效订单'].sum()}")
    #     print(f"平台收入：{daily['收入'].sum():.2f} 元")
    #     print("字段、空值、重复记录及收入核对通过")
    combined = load_store_daily(report_files)

    print(f"\n合并后数据行数：{len(combined)}")
    print(
        "日期范围：",
        combined["日期"].min().date(),
        "至",
        combined["日期"].max().date()
    )
    print(f"有效订单总数：{combined['有效订单'].sum()}")
    print(f"平台收入合计：{combined['收入'].sum():.2f}元")
    print("跨文件重复检查通过")

    monthly = summarize_store_monthly(combined)

    print("\n月度经营对比：")
    print(
        monthly.to_string(
            index=False,
            float_format=lambda value: f"{value:.2f}"#float_format 只控制打印时保留两位小数，不会改变表中的计算精度
        )
    )
    # 获取指定月份的每日推广费用表数据
    promotion = read_promotion_daily(SUPPLEMENT_FILE)
    # 汇总每月的推广费用
    promotion_monthly = (
        promotion.assign(
            月份 = promotion["日期"].dt.to_period("M").astype(str)
        )
        .groupby(["门店编号","月份"],as_index=False)
        .agg(
            已记录天数=("日期","nunique"),
            推广费用=("推广费用","sum")
        )
    )

    print("\n推广费用核对：")
    print(promotion_monthly.to_string(index=False))

    merged = merge_promotion(combined,promotion)
    print(f"\n关联前：{len(combined)}行，关联后：{len(merged)}行")
    # 获取未与门店日报表匹配的数据
    unmatched = merged.loc[
        merged["推广匹配状态"] == "left_only",
        ["门店编号","日期"]
    ]

    if not unmatched.empty:
        print("\n以下门店日期为匹配到推广费用：")
        print(unmatched.to_string(index=False))
    # 汇总关联的推广费用和门店日报表月数据["门店编号","月份","门店数据天数","费用已记录天数","已记录推广费用","费用未记录天数"]
    coverage = (
        merged.assign(月份=merged["日期"].dt.strftime("%Y-%m"))
        .groupby(["门店编号","月份"],as_index=False)
        .agg(
            门店数据天数=("日期","nunique"),#nunique用来统计唯一值个数
            费用已记录天数=("推广费用","count"),#count统计费用费用记录数，金额为0也算已记录
            已记录推广费用=("推广费用",lambda s: s.sum(min_count=1)),#sum(min_count=1) 避免某个月完全没有费用记录时，被求合成0元
        )
    )

    coverage["费用未记录天数"] = (
        coverage["门店数据天数"] - coverage["费用已记录天数"]
    )

    print("\n推广费用关联核对：")
    print(coverage.to_string(index=False))

    """读取订单报表数据"""
    order_files = sorted(
        SOURCE_DIR.glob("2026-*/订单报表/*订单创建日期.xlsx")
    )
    order_files = [p for p in order_files if not p.name.startswith("~$")]

    if not order_files:
        raise FileNotFoundError("没有找到按订单创建日期导出的报表")
    # 读取所有按订单创建日期导出的订单报表
    for path in order_files:
        orders = read_orders(path)
        print(f"\n订单文件：{path.name}")
        print(f"订单记录数：{len(orders)}")
        print(orders["订单状态"].value_counts().to_string())
    #     保留所有原订单，只在成交金额汇总时筛选完结订单
    completed = orders.loc[orders["订单状态"] == "订单完结"]
    # 对每个金额列分别求和，返回一个 Series。如果没有任何完结订单，各列合计会显示为缺失值，不会自动显示为0元。
    # min_count=1表示统计非空值数量，不是大于0的数量，所以0也是有效数据；它不能保证数据完整。 [10, NaN] 仍然会算出10，因为已经满足“至少1个非空值”。
    amount_summary = completed[
        ["顾客实付", "商家活动成本", "平台补贴", "活动总补贴"]
    ].sum(min_count=1)

    print("完结订单金额汇总：")
    print(amount_summary.to_string(float_format=lambda x: f"{x:.2f}"))
    """获取多个订单报表数据合并的结果"""
    all_orders = load_orders(order_files)
    completed = all_orders.loc[
        all_orders["订单状态"] == "订单完结"
    ]

    print(f"\n合并后全部订单：{len(all_orders)}")
    print(f"其中完结订单：{len(completed)}")
    print("跨文件订单重复检查通过")

    order_monthly = (
        completed.assign(
            月份=completed["下单时间"].dt.strftime("%Y-%m")
        )
        .groupby(["门店编号","月份"], as_index=False)
        .agg(
            完结订单数=("订单单号","size"),
            顾客实付=("顾客实付","sum")

        )
    )

    print("\n完结订单月度汇总：")
    print(order_monthly.to_string(index=False))

    check = reconcile_orders(combined,all_orders)

    print("\n逐日对账结果：")
    print(check["对账结果"].value_counts().to_string())

    issue = check.loc[
        ~check["对账结果"] .isin(["通过","零单一致"])]
    # .isin() 判断是否属于这两个状态，前面的 ~ 表示取反
    if not issue.empty:
        print("\n需要核验的日期：")
        print(issue.to_string(index=False))

    order_items = build_order_items(all_orders)
    print(f"\n商品条目行数：{len(order_items)}")
    print(f"商品数量合计：{order_items['数量'].sum()}")
    print(f"报表小计合计：{order_items['报表小计'].sum():.2f}元")
    print(order_items.head(5).to_string(index=False))

    """平台商品名称和标准商品名称映射"""
    product_mapping = read_product_mapping(SUPPLEMENT_FILE)

    print("\n商品名称映射检查：")
    print(f"平台名称数量：{len(product_mapping)}")
    print(
        "自定义商品编码数量：",
        product_mapping["自定义商品编码"].nunique() #去重并计数
    )

    print(product_mapping.head(5).to_string(index=False))

    matched_items = match_product_names(order_items,product_mapping)
    date_columns = [
        "平台商品名称",
        "标准商品名称",
        "名称生效日期",
        "名称失效日期",
    ]

    print("\n名称有效期字段类型：")
    print(product_mapping[date_columns].dtypes.to_string())

    print("\n名称有效期记录：")
    print(
        product_mapping[date_columns]
        .drop_duplicates()
        .to_string(index=False)
    )

    package_components = build_package_components(matched_items)
    matched_components = match_component_names(
        package_components,product_mapping
    )
    # 商品名称有效期校验测试
    matched_items = check_name_dates(matched_items)
    matched_components = check_name_dates(matched_components)
    for label, data in [
        ("商品明细", matched_items),
        ("套餐组件", matched_components),
    ]:
        print(f"\n{label}名称有效期检查：")
        print(data["名称有效期检查"].value_counts().to_string())
        issues = data.loc[data["名称有效期检查"] != "通过"]
        print(issues[[
            "订单单号", "下单日期", "平台商品名称",
            "名称生效日期", "名称失效日期", "名称有效期检查",
        ]].head(20).to_string(index=False))


    print("\n套餐组件名称关联结果：")
    print(
        matched_components["组件名称匹配状态"]
        .value_counts().to_string()
    )

    unmatched_components = matched_components.loc[
        matched_components["组件名称匹配状态"] == "left_only"
    ]

    print("\n未匹配的组件名称：")
    print(
        unmatched_components["组件原文名称"]
        .value_counts()
        .rename_axis("组件名称")
        .reset_index(name="明细出现次数")
        .to_string(index=False)
    )
    print("\n套餐组件展开结果：")
    print(f"组件明细行数：{len(package_components)}")
    print(package_components["数量核验状态"].value_counts().to_string())
    print(package_components.head(5).to_string(index=False))

    pending = package_components.loc[
        package_components["数量核验状态"] == "缺少数量"
    ]
    print("\n数量待核验的组件：")
    print(pending.to_string(index=False))


    print("\n商品名称关联结果：")
    print(f"关联前：{len(order_items)}行")
    print(f"关联后：{len(matched_items)}行")
    print(matched_items["名称匹配状态"].value_counts().to_string())

    unmatched = matched_items.loc[
        matched_items["名称匹配状态"] == "left_only",
    ]
    print("\n套餐名称识别检查：")
    package_rows = matched_items.loc[
        matched_items["套餐选项原文"].notna(),
        ["商品原文名称","标准商品名称","套餐选项原文","名称匹配状态"]
    ]
    print(package_rows.head(3).to_string(index=False))

    print(f"\n未匹配的不同名称数量：{unmatched['商品原文名称'].nunique()}")
    if not unmatched.empty:
        print(
            unmatched["商品原文名称"]
            .value_counts()
            .rename_axis("未匹配商品名称")
            .reset_index(name="明细出现次数")
            .to_string(index=False)

        )

    structure = check_package_structure(matched_items, package_components)
    print("\n套餐结构初检：")
    print(structure["结构初检"].value_counts().to_string())
    print(structure.loc[structure["结构初检"] != "通过"].to_string(index=False))

    costs = read_product_costs(SUPPLEMENT_FILE)

    component_costs = attach_product_costs(matched_components, costs)
    component_costs = calculate_component_food_costs(component_costs)
    print("\n套餐组件食材成本检查：")
    print(component_costs["组件食材成本检查"].value_counts().to_string())

    columns = [
        "订单单号", "条目序号", "标准商品名称",
        "组件实际数量", "食材单位成本", "组件食材成本",
        "组件食材成本检查", "组件成本问题",
    ]
    print(component_costs[columns].head(10).to_string(index=False))
    print("\n待核验组件：")
    print(component_costs.loc[
              component_costs["组件食材成本检查"] != "通过", columns
          ].to_string(index=False))

    if not matched_items["是否套餐"].isin(["是", "否"]).all():
        raise ValueError("存在缺失或无法识别的套餐标记")
    """套餐食材成本计算测试"""
    package_food_costs = summarize_package_food_costs(
        component_costs,structure
    )

    print("\n套餐食材成本汇总：")
    print(f"套餐条目数：{len(package_food_costs)}")
    print(package_food_costs["套餐食材汇总检查"].value_counts().to_string())
    print(package_food_costs[[
        "订单单号", "条目序号", "套餐名称",
        "组件行数", "套餐食材成本", "套餐食材汇总检查",
    ]].head(10).to_string(index=False))


    """套餐基础包装成本计算测试，不包括小吃、饮料的额外包装"""
    package_items = matched_items.loc[matched_items["是否套餐"] == "是"].copy()
    package_base_costs = attach_product_costs(package_items, costs)
    package_base_costs = calculate_package_base_packaging(package_base_costs)

    print("\n套餐基础包装检查：")
    print(package_base_costs["基础包装检查"].value_counts().to_string())
    print(package_base_costs[[
        "订单单号", "条目序号", "标准商品名称", "数量",
        "包装耗材单位成本", "套餐基础包装成本",
        "基础包装检查", "基础包装问题",
    ]].to_string(index=False))
    """计算套餐组件额外包装成本测试"""
    component_packaging = calculate_extra_packaging(component_costs, structure)
    print("\n组件额外包装检查：")
    print(component_packaging["额外包装检查"].value_counts().to_string())
    print(component_packaging[[
        "订单单号", "条目序号", "标准商品名称", "组件分组",
        "组件实际数量", "包装耗材单位成本", "包装处理方式",
        "组件额外包装成本", "额外包装检查",
    ]].to_string(index=False))

    """
    套餐包装成本＝基础包装成本＋组件额外包装成本
    套餐食材包装合计＝套餐食材成本＋套餐包装成本
    套餐成本合并检查
    """
    package_costs = combine_package_costs(
        package_base_costs, package_food_costs, component_packaging
    )
    print("\n套餐成本合并检查：")
    print(package_costs["套餐成本检查"].value_counts().to_string())
    print(package_costs[[
        "订单单号", "条目序号", "标准商品名称", "数量",
        "商品食材成本", "套餐基础包装成本", "额外包装小计",
        "商品包装成本", "食材包装成本合计", "套餐成本检查",
    ]].to_string(index=False))



    regular_items = matched_items.loc[
        matched_items["是否套餐"] == "否"
    ].copy()
    regular_costs = attach_product_costs(regular_items,costs)
    regular_costs = calculate_regular_costs(regular_costs)
    print("\n普通商品成本计算检查")
    print(regular_costs["成本计算检查"].value_counts().to_string())
    print(regular_costs[[
        "标准商品名称", "数量", "商品食材成本",
        "商品包装成本", "成本计算检查", "成本问题",
    ]].head(10).to_string(index=False))

    issues = regular_costs.loc[regular_costs["成本计算检查"] != "通过"]
    print("\n待核验记录：")
    print(issues[[
        "订单单号", "标准商品名称", "下单日期",
        "成本生效日期", "成本结束日期", "成本问题",
    ]].to_string(index=False))


    print("\n普通商品成本关联：")
    print(f"关联前：{len(regular_items)}行，关联后：{len(regular_costs)}行")
    print(regular_costs["成本资料检查"].value_counts().to_string())

    print(regular_costs[[
        "标准商品名称", "数量", "成本计费单位",
        "食材单位成本", "包装耗材单位成本", "成本资料检查",
    ]].head(10).to_string(index=False))

    """套餐和普通商品成本合并测试"""
    item_costs = combine_item_costs(
        matched_items, regular_costs, package_costs
    )
    print("\n全部商品成本合并检查：")
    print(f"原商品条目：{len(matched_items)}，成本条目：{len(item_costs)}")
    print(item_costs["成本来源"].value_counts().to_string())
    print(item_costs["商品成本检查"].value_counts().to_string())
    print(item_costs[[
        "订单单号", "条目序号", "标准商品名称", "数量",
        "成本来源", "商品食材成本", "商品包装成本",
        "食材包装成本合计", "商品成本检查",
    ]].head(10).to_string(index=False))

    """订单成本汇总检查"""
    order_costs = summarize_order_costs(all_orders, item_costs)
    print("\n订单成本汇总检查：")
    print(f"订单记录数：{len(order_costs)}")
    print(order_costs["订单成本检查"].value_counts().to_string())
    print(order_costs.head(10).to_string(index=False))
    print("\n待核验订单：")
    print(order_costs.loc[
              order_costs["订单成本检查"] != "通过"
              ].to_string(index=False))
    """每日成本检查"""
    daily_costs = build_daily_costs(combined, order_costs, check)
    print("\n每日成本检查：")
    print(f"记录数：{len(daily_costs)}")
    print(daily_costs["每日成本检查"].value_counts().to_string())
    columns = [
        "日期", "有效订单", "成本订单数", "收入",
        "每日食材成本", "每日包装成本", "每日成本检查",
    ]
    print(daily_costs[columns].head(15).to_string(index=False))
    print("\n待核验日期：")
    print(daily_costs.loc[daily_costs["每日成本检查"] == "待核验", columns]
          .to_string(index=False))


    print(f"\n成本表记录数：{len(costs)}")

    missing_food = costs.loc[
        costs["食材单位成本"].isna(),
        ["自定义商品编码", "商品或耗材名称", "包装耗材单位成本"]
    ]
    print("\n食材单位成本为空的商品：")
    print(missing_food.to_string(index=False))
    """每日预计收入扣除食材、包装成本以及推广费用后的余额检查"""
    daily_input = daily_costs[[
        "门店编号", "日期", "收入", "每日食材成本",
        "每日包装成本", "每日成本检查",
    ]].copy()
    promotion_input = promotion[["门店编号", "日期", "推广费用"]].copy()
    daily_balance = calculate_daily_balance(daily_input, promotion_input)
    print("\n每日余额检查：")
    print(daily_balance["余额检查"].value_counts().to_string())
    print(daily_balance.head(15).to_string(index=False))

    """月度余额汇总检验"""
    monthly_input = daily_balance[[
        "门店编号", "日期", "推广费用",
        "扣食材包装后余额", "扣推广后余额", "余额检查",
    ]].copy()
    monthly_balance = summarize_monthly_balance(monthly_input)
    print("\n月度余额汇总：")
    print(monthly_balance.to_string(
        index=False, float_format=lambda value: f"{value:.2f}"
    ))
    """
    把月度余额汇总展示到网页看板中
    为避免在 app.py 再复制一遍计算代码，先采用：main.py计算 → 导出月度结果CSV → app.py读取并展示
                    
    """
    balance_columns = [
        "门店编号", "月份", "数据天数", "当月应有天数",
        "推广已记录天数", "月度扣食材包装后余额",
        "月度扣推广后余额", "月度检查",
    ]
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    balance_file = OUTPUT_DIR / "月度余额.csv"
    monthly_balance[balance_columns].to_csv(
        balance_file, index=False, encoding="utf-8-sig"  #index=False 不导出行索引，utf-8-sig 方便 Excel 正确识别中文。
    )
    print(f"\n月度余额已导出：{balance_file}")


    """检验文件是否发生变法"""
    if signature_before != input_signature():
        raise ValueError("计算期间输入文件发生变化，请重新运行main.py")

    metadata = {
        "inputs": signature_before,#inputs 保存输入文件签名
        "output_hash": file_hash(balance_file),#output_hash 保存CSV签名
    }
    balance_file.with_suffix(".json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()