# 数据字典与模拟输入设计

本项目不公开餐饮店的原始报表。公开作品集应使用合成数据或脱敏数据，只保留真实项目的数据粒度和业务逻辑，不暴露真实订单号、门店号、客户信息、商品价格或账单记录。

## 数据集概览

| 文件 | 一行代表什么 | 主键 | 主要用途 |
|---|---|---|---|
| `orders.csv` | 一个外卖平台订单 | `platform + order_id` | 订单状态、结算和经营日期核对 |
| `order_items.csv` | 一笔订单中的一个商品行 | `platform + order_id + item_seq` | 商品映射、套餐拆分和成本计算 |
| `store_daily.csv` | 某平台某门店某一天 | `platform + store_id + date` | 日收入、流量和订单对账 |
| `cost_rules.csv` | 一个标准商品在一个有效期内的成本规则 | `standard_product_name + effective_from` | 食材和包装成本匹配 |
| `promotion_daily.csv` | 某门店某天某推广工具 | `platform + store_id + date + promotion_tool` | 推广费用匹配和覆盖检查 |
| `shared_expenses.csv` | 某门店某月的一项共同费用 | `store_group + month + expense_type` | 房租、水电、人工等期间费用归集 |

## 模拟 CSV 表头

下面只是示例表头，不是真实数据：

```csv
# orders.csv
platform,order_id,store_id,order_date,completion_time,order_status,valid_order,pre_order_flag,customer_paid,product_original_amount,packaging_fee,platform_subsidy,merchant_subsidy,commission,delivery_service_fee,platform_promotion_fee,settlement_amount

# order_items.csv
platform,order_id,item_seq,platform_product_name,standard_product_name,item_type,choice_detail,quantity,unit_ingredient_cost,unit_packaging_cost,cost_status,source_file

# store_daily.csv
platform,store_id,date,valid_orders,platform_report_income,gross_sales,platform_expenses,exposure_users,store_entry_users,order_users,new_customer_exposure,new_customer_entries,new_customer_orders,returning_customer_exposure,returning_customer_entries,returning_customer_orders

# cost_rules.csv
standard_product_name,ingredient_cost,base_packaging_cost,packaging_rule,cost_lower_bound,cost_upper_bound,effective_from,effective_to,source_note

# promotion_daily.csv
platform,store_id,date,promotion_tool,recorded_spend,estimated_flag,source_note

# shared_expenses.csv
store_group,month,expense_type,amount,allocation_basis,source_note
```

## 模拟数据示例

以下金额、订单号和门店号均为虚构，只用于展示格式：

```csv
platform,order_id,store_id,order_date,completion_time,order_status,valid_order,pre_order_flag,customer_paid,product_original_amount,packaging_fee,platform_subsidy,merchant_subsidy,commission,delivery_service_fee,platform_promotion_fee,settlement_amount
platform_a,ORD-DEMO-0001,STORE-DEMO-01,2026-09-08,2026-09-08 12:18:00,completed,1,0,25.80,40.00,1.00,4.00,10.20,2.10,3.20,0.00,20.30
platform_b,ORD-DEMO-0002,STORE-DEMO-01,2026-09-09,2026-09-09 11:05:00,completed,1,1,29.90,57.00,2.00,7.00,18.10,2.40,4.00,0.00,23.40
```

## 主要字段说明

### `orders.csv`

| 字段 | 类型 | 含义 |
|---|---|---|
| `platform` | 字符串 | 脱敏后的平台名称，如 `platform_a`。 |
| `order_id` | 字符串 | 订单号。必须按文本读取，避免长编号被四舍五入。 |
| `store_id` | 字符串 | 脱敏后的门店编号。 |
| `order_date` | 日期 | 订单报表中的日期。 |
| `completion_time` | 日期时间/空值 | 完成时间；取消或待核验订单可能为空。 |
| `order_status` | 字符串 | 统一后的订单状态，如 `completed`、`cancelled`、`refund`。 |
| `valid_order` | 整数 | 平台是否认定为有效订单。 |
| `pre_order_flag` | 整数 | 是否为预订单，可能需要调整经营归属日期。 |
| `customer_paid` | 小数 | 顾客实付金额。 |
| `product_original_amount` | 小数 | 商品优惠前金额。 |
| `packaging_fee` | 小数 | 订单打包费。 |
| `platform_subsidy` | 小数 | 平台承担的补贴。 |
| `merchant_subsidy` | 小数 | 商家承担的补贴。 |
| `commission` | 小数 | 平台佣金。 |
| `delivery_service_fee` | 小数 | 平台报表中的配送服务费。 |
| `platform_promotion_fee` | 小数 | 从商家账户扣除的推广费用。 |
| `settlement_amount` | 小数 | 源报表扣费后的结算金额，不等于利润。 |

### `order_items.csv`

| 字段 | 类型 | 含义 |
|---|---|---|
| `item_seq` | 整数 | 商品在订单中的序号。 |
| `platform_product_name` | 字符串 | 平台原始商品名或套餐名。 |
| `standard_product_name` | 字符串/空值 | 映射后的标准商品名，用于成本匹配。 |
| `item_type` | 字符串 | 普通商品、套餐或套餐组件。 |
| `choice_detail` | 字符串/空值 | 平台提供的套餐选择详情。 |
| `quantity` | 整数 | 商品或组件数量。 |
| `unit_ingredient_cost` | 小数/空值 | 单位食材成本。 |
| `unit_packaging_cost` | 小数/空值 | 按包装规则计算的单位包装成本。 |
| `cost_status` | 字符串 | 标准成本、已确认区间、排除或待核验。 |
| `source_file` | 字符串 | 脱敏后的来源文件名，用于追溯。 |

### `store_daily.csv`

| 字段 | 类型 | 含义 |
|---|---|---|
| `date` | 日期 | 门店日报日期。 |
| `valid_orders` | 整数 | 平台日报中的有效订单数。 |
| `platform_report_income` | 小数 | 看板使用的平台报表收入，尚未扣食材、包装、推广和共同期间费用。 |
| `gross_sales` | 小数 | 报表中的营业额或销售额。 |
| `platform_expenses` | 小数 | 门店日报列出的平台支出。 |
| `exposure_users` | 整数 | 日曝光人数，不一定是整月去重人数。 |
| `store_entry_users` | 整数 | 日进店人数。 |
| `order_users` | 整数 | 平台提供的日下单人数或下单量代理。 |
| `new_customer_exposure` / `returning_customer_exposure` | 整数 | 新客、老客曝光拆分。 |
| `new_customer_entries` / `returning_customer_entries` | 整数 | 新客、老客进店拆分。 |
| `new_customer_orders` / `returning_customer_orders` | 整数 | 新客、老客下单拆分。 |

流量指标按日汇总到所选月份，因此是“日累计人数”，不是月度去重人数。如果平台允许用户从历史订单、收藏夹或搜索直接下单，也不能把它们简单解释成严格的人数漏斗。

### `cost_rules.csv`

| 字段 | 类型 | 含义 |
|---|---|---|
| `standard_product_name` | 字符串 | 标准商品或组件名。 |
| `ingredient_cost` | 小数 | 单位食材成本。 |
| `base_packaging_cost` | 小数 | 基础包装成本。 |
| `packaging_rule` | 字符串 | 例如每份一个盒子、每四只共用一个盒子。 |
| `cost_lower_bound` / `cost_upper_bound` | 小数 | 套餐选择缺失时的成本区间。 |
| `effective_from` / `effective_to` | 日期 | 成本规则有效期。 |
| `source_note` | 字符串 | 业务确认或数据来源说明。 |

### `promotion_daily.csv` 与 `shared_expenses.csv`

推广表按平台、门店、日期和推广工具拆分，避免把账户充值误认为推广消耗，也避免把不同推广工具混在一起。`estimated_flag` 用来区分真实记录和用户确认的估算值。

共同费用按月记录，因为房租、水电和人工属于期间费用，而不是某一笔订单的直接成本。如果多个平台共用场地、厨房和人员，需要同时记录费用分摊依据。

## 项目中的数据质量规则

- 长订单号按字符串读取。
- 连接前统一日期格式。
- 主键重复时停止计算，不静默去重。
- 订单级表和商品行级表合并前先确认粒度，避免金额被重复放大。
- 缺少推广记录不自动当成 0 元。
- 只有在业务确认“取消且未出餐”时，才排除食材和包装成本。
- 套餐选择缺失时使用成本区间，不伪造精确值。
- 平台报表收入、结算金额、经营余额和净利润是不同指标。
