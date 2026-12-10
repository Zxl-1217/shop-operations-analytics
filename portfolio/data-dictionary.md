# Data Dictionary and Synthetic Input Design

This project intentionally does not publish the restaurant's original exports. The public portfolio should use synthetic or anonymized fixtures that preserve the same data grain and business logic without exposing real order IDs, store IDs, customer information, product prices, or settlement records.

## Dataset overview

| File | One row represents | Primary key | Main use |
|---|---|---|---|
| `orders.csv` | One marketplace order | `platform + order_id` | Order status, settlement and business-date reconciliation |
| `order_items.csv` | One product line inside an order | `platform + order_id + item_seq` | Product mapping, bundle decomposition and cost calculation |
| `store_daily.csv` | One platform store on one date | `platform + store_id + date` | Daily revenue, traffic and order reconciliation |
| `cost_rules.csv` | One standard product cost rule during one validity period | `standard_product_name + effective_from` | Ingredient and packaging cost lookup |
| `promotion_daily.csv` | One promotion tool for one store on one date | `platform + store_id + date + promotion_tool` | Promotion-spend matching and coverage checks |
| `shared_expenses.csv` | One store's shared expense record for one month | `store_group + month + expense_type` | Rent, utilities and labor allocation |

## Synthetic CSV headers

These are representative headers, not real records:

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

## Example synthetic records

The values below are fabricated for demonstration only:

```csv
platform,order_id,store_id,order_date,completion_time,order_status,valid_order,pre_order_flag,customer_paid,product_original_amount,packaging_fee,platform_subsidy,merchant_subsidy,commission,delivery_service_fee,platform_promotion_fee,settlement_amount
platform_a,ORD-DEMO-0001,STORE-DEMO-01,2026-09-08,2026-09-08 12:18:00,completed,1,0,25.80,40.00,1.00,4.00,10.20,2.10,3.20,0.00,20.30
platform_b,ORD-DEMO-0002,STORE-DEMO-01,2026-09-08,2026-09-09 11:05:00,completed,1,1,29.90,57.00,2.00,7.00,18.10,2.40,4.00,0.00,23.40
```

## Field definitions

### `orders.csv`

| Field | Type | Definition |
|---|---|---|
| `platform` | string | Anonymized marketplace identifier, such as `platform_a`. |
| `order_id` | string | Order identifier. Kept as text so long IDs are not rounded. |
| `store_id` | string | Anonymized store identifier. |
| `order_date` | date | Date supplied by the order export. |
| `completion_time` | datetime/null | Completion timestamp; may be missing for cancelled or unresolved orders. |
| `order_status` | string | Normalized status such as `completed`, `cancelled`, or `refund`. |
| `valid_order` | integer | Whether the platform considers the row an effective order. |
| `pre_order_flag` | integer | Whether the order was placed in advance and may need an operational-date adjustment. |
| `customer_paid` | decimal | Amount paid by the customer according to the source report. |
| `product_original_amount` | decimal | Product amount before selected platform or merchant discounts. |
| `packaging_fee` | decimal | Packaging fee charged on the order. |
| `platform_subsidy` | decimal | Amount funded by the platform. |
| `merchant_subsidy` | decimal | Amount funded by the merchant. |
| `commission` | decimal | Marketplace commission. |
| `delivery_service_fee` | decimal | Delivery-related fee reported by the platform. |
| `platform_promotion_fee` | decimal | Promotion fee deducted from the merchant account. |
| `settlement_amount` | decimal | Settlement amount after source-reported deductions; not the same as profit. |

### `order_items.csv`

| Field | Type | Definition |
|---|---|---|
| `item_seq` | integer | Item position inside the order. |
| `platform_product_name` | string | Original product or bundle name from the marketplace. |
| `standard_product_name` | string/null | Mapped internal product name used for cost lookup. |
| `item_type` | string | For example `regular_product`, `bundle`, or `bundle_component`. |
| `choice_detail` | string/null | Selected bundle components when the platform provides them. |
| `quantity` | integer | Quantity of this item or component. |
| `unit_ingredient_cost` | decimal/null | Ingredient cost per unit after standard mapping. |
| `unit_packaging_cost` | decimal/null | Packaging cost per unit under the applicable packaging rule. |
| `cost_status` | string | `standard_cost`, `confirmed_range`, `excluded`, or `needs_review`. |
| `source_file` | string | Sanitized source filename for traceability. |

### `store_daily.csv`

| Field | Type | Definition |
|---|---|---|
| `date` | date | Operating/report date. |
| `valid_orders` | integer | Effective orders reported by the marketplace. |
| `platform_report_income` | decimal | Platform daily income measure used for the dashboard before food, packaging, promotion and shared expenses. |
| `gross_sales` | decimal | Sales or turnover before reported deductions. |
| `platform_expenses` | decimal | Expenses shown in the daily store report. |
| `exposure_users` | integer | Daily exposure count; not necessarily unique monthly users. |
| `store_entry_users` | integer | Daily store-entry count. |
| `order_users` | integer | Daily order count/person proxy supplied by the platform. |
| `new_customer_exposure` / `returning_customer_exposure` | integer | Exposure split by customer segment. |
| `new_customer_entries` / `returning_customer_entries` | integer | Store-entry split by customer segment. |
| `new_customer_orders` / `returning_customer_orders` | integer | Orders split by customer segment. |

Traffic metrics are summed across days for a selected month. They are therefore daily aggregates, not deduplicated monthly users, and should not be presented as a strict person-level funnel when the platform's counting rules allow direct ordering from history or search.

### `cost_rules.csv`

| Field | Type | Definition |
|---|---|---|
| `standard_product_name` | string | Canonical product or component name. |
| `ingredient_cost` | decimal | Standard ingredient cost for the unit. |
| `base_packaging_cost` | decimal | Base packaging cost before quantity-specific rules. |
| `packaging_rule` | string | Rule such as one box per item or one box per four pieces. |
| `cost_lower_bound` / `cost_upper_bound` | decimal | Cost interval when bundle choices are incomplete. |
| `effective_from` / `effective_to` | date | Validity window for the rule. |
| `source_note` | string | Business confirmation or source reference. |

### `promotion_daily.csv` and `shared_expenses.csv`

Promotion rows separate marketplace, store, date and tool so that a recharge is not mistaken for consumption and different tools are not mixed. `estimated_flag` distinguishes a confirmed spend record from a user-approved estimate.

Shared expenses are kept at monthly grain because rent, utilities and labor were allocated to the store as period costs rather than assigned to individual orders. The allocation basis must be documented whenever an expense is shared across platforms.

## Data-quality rules represented by the model

- Long order IDs are read as strings.
- Dates are normalized before joins.
- Duplicate keys are rejected before aggregation.
- Order-level and item-level tables are not joined without controlling the data grain.
- Missing promotion spend is not silently changed to zero.
- Cancelled, unprepared orders can be excluded from food and packaging cost only when the business rule confirms that treatment.
- Missing bundle choices are represented by a cost range instead of an invented point estimate.
- Platform report income, settlement amount, operating balance and net profit are different measures.
