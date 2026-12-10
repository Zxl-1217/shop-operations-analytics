# Code Architecture

The project is organized as a small analytical pipeline rather than one large notebook. The design separates source ingestion, business-rule validation, cost calculation, aggregation and presentation so that a platform-specific rule can be changed without rewriting the dashboard.

## High-level flow

```text
Synthetic or private platform exports
        |
        v
Input readers and schema checks
        |
        v
Date, status, product and platform normalization
        |
        +--> Order reconciliation
        +--> Product and bundle mapping
        +--> Ingredient and packaging cost calculation
        +--> Promotion and settlement reconciliation
        |
        v
Daily operating table
        |
        v
Monthly platform and same-store summaries
        |
        +--> CSV/JSON snapshots
        +--> Markdown audit reports
        +--> Streamlit dashboard
```

## Module layers

| Layer | Main files | Responsibility |
|---|---|---|
| Configuration | `shop_analytics/config.py` | Centralizes project, source, supplement and output paths. |
| Input ingestion | `shop_analytics/store.py`, `orders.py`, `expenses.py`, `inspect_jd_reports.py` | Reads CSV/Excel exports, preserves identifiers as text, validates required columns and normalizes dates. |
| Product normalization | `shop_analytics/order_items.py`, `products.py` | Splits order item text, maps platform product names to standard names and expands bundles into components. |
| Cost model | `shop_analytics/costs.py` | Matches ingredient and packaging rules by product and effective date; returns exact costs or a lower/upper interval when a choice is missing. |
| Platform rules | `shop_analytics/meituan.py`, `jd.py`, `meituan_exclusions.py`, `meituan_self_orders.py` | Encodes marketplace-specific income, recharge, promotion, cancellation, self-order and settlement rules. |
| Reconciliation | `shop_analytics/reconciliation.py`, `check_meituan_order_costs.py`, `check_jd_balance.py`, `check_meituan_balance.py` | Compares order exports with daily store reports and prevents incomplete days from being treated as reliable balances. |
| Snapshot control | `shop_analytics/snapshots.py` | Records input/code signatures and warns when a displayed result is stale after a source or code change. |
| Calculation entry points | `main.py`, `check_*.py` | Runs the full calculation or a focused diagnostic check. `check_*.py` files are an analysis toolbox, not all mandatory dependencies of `main.py`. |
| Dashboard data adapters | `shop_analytics/platform_dashboard.py` | Converts Meituan and JD daily reports into common display fields without changing the balance calculation. |
| Presentation | `app.py`, `meituan_dashboard.py`, `jd_dashboard.py`, `same_store_dashboard.py` | Provides platform selectors, monthly cards, traffic conversion, promotion views, trends and balance details. |
| Regression checks | `test_*.py` | Tests business rules such as order parsing, package rules, cancellations, costs and same-store aggregation. |

## `main.py` execution chain

The full model can be read as the following dependency chain:

1. `config.py` defines where reports, supplements and outputs live.
2. Daily store reports, order reports, cost files, product mappings, promotion records and shared expenses are loaded.
3. Input schemas, dates, identifiers and duplicate keys are validated.
4. Order rows are reconciled with store-day rows. Pre-orders can be assigned to an operating date while the original source date is retained.
5. Platform product names are mapped to standard products. Bundle components are expanded when the source provides enough detail.
6. Ingredient and packaging costs are calculated per order. A missing bundle choice produces a cost interval rather than an invented average.
7. Platform fees, promotion spend, account recharges, refunds and confirmed exclusions are applied according to the platform-specific rules.
8. Order-level costs roll up to daily balances, then to monthly platform balances and same-store totals.
9. Results and input signatures are written to the output snapshot used by the dashboard.

The dashboard reads the calculated results and selected daily source metrics for presentation. It does not silently replace the calculation rules or turn a platform balance into net profit.

## Data grain and join safety

| Object | One row means | Safe key to check before merging |
|---|---|---|
| Order table | One order | `platform + order_id` |
| Order-item table | One item line in one order | `platform + order_id + item_seq` |
| Expanded component table | One component inside one bundle | `platform + order_id + item_seq + component_seq` |
| Store daily table | One platform/store/date | `platform + store_id + date` |
| Promotion table | One platform/store/date/tool | `platform + store_id + date + promotion_tool` |
| Cost rule table | One product/effective-date rule | `standard_product_name + effective_from` |
| Monthly summary | One platform/store/month | `platform + store_id + month` |

The most important join rule is to validate the expected relationship before combining tables. A one-to-one merge should use `validate="one_to_one"`; otherwise a repeated order key can multiply revenue or cost without an obvious error.

## Why the architecture matters

- Platform differences stay isolated instead of being hidden inside generic calculations.
- Every important output can be traced back to a source file, date, rule or manual confirmation.
- Uncertain bundle choices remain visible as ranges.
- Daily and monthly reconciliation checks make missing days and mismatched order counts visible.
- The dashboard can evolve independently from the offline calculation and audit reports.

## Focused scripts versus core pipeline

`check_*.py` scripts answer focused questions such as promotion efficiency, product candidates, package ranges or month-over-month drivers. `inspect_*.py` scripts explore the structure of a new export. `test_*.py` scripts protect confirmed rules. They should be described as supporting tools around the core pipeline, not as a single linear chain that must all run before the dashboard starts.
