# Case Study: From Marketplace Exports To A Trustworthy Store Operating Model

## Context

I run a small restaurant business across three delivery marketplaces. Each platform provided a different export format, and the same commercial event could appear in an order report, a daily store report and a settlement ledger. I built an operating model to answer a simple but difficult question: is the store making enough contribution to cover its shared kitchen, staff and premises costs?

This is an independent portfolio project using anonymized marketplace names. The figures below are from a September 2026 snapshot. Customer-level and store-identifying details are intentionally omitted.

## The Analytical Challenge

The first version of the analysis was not trustworthy enough to support a business decision. Several issues had to be resolved:

- A pre-order could be placed on one date and completed on another.
- A cancelled order could be present in the order export even though no food was made.
- A bundle could contain required components whose individual choices were missing from the platform download.
- Packaging cost depended on merchant rules, not just on the number of product rows.
- A settlement workbook contained order rows, insurance, promotion spend, recharges, refunds and account transfers together.
- A promotion amount in the order report could already be included in the settlement amount.
- Three platforms shared one kitchen, staff and premises, so rent and wages had to be deducted once at the store level rather than three times.

## Approach

### 1. Define the business entities and grain

I separated the model into four grains:

| Grain | Example | Why it matters |
|---|---|---|
| Order | One marketplace order | Revenue, status and customer-facing activity |
| Item line | One product row within an order | Product mapping and ingredient cost |
| Settlement transaction | One money movement | Receivable, fee, refund or recharge |
| Store-month | One shared store in one month | Rent, wages and utilities |

This prevented a common mistake: treating every spreadsheet row as an order or treating a recharge as a cost.

### 2. Build explicit business rules

The model records rules as code and keeps the source text alongside the calculated result:

- effective dates for ingredient and packaging costs;
- product aliases across marketplaces;
- bundle component quantities;
- packaging capacity and non-combinable packaging rules;
- cancellation and unprepared-order exclusions;
- pre-order operational-date assignment;
- platform settlement sign conventions;
- shared-cost allocation at the store level.

### 3. Reconcile before interpreting

Each stage has a check: expected columns, date coverage, duplicate detection, order coverage, item sequence coverage, cost completeness, ledger coverage and balance arithmetic. A report is allowed to stop with a failure instead of silently filling a missing value.

### 4. Preserve uncertainty

When a bundle's choices were unavailable, I calculated a lower and upper standard-cost bound. Reports show the range and label the result as “pending” or “cross-zero” where appropriate. This was more useful than reporting a precise-looking but unsupported margin.

## September 2026 Results

The store operated for 28 days and had 630 valid cost orders across the three marketplaces.

| Metric | Result |
|---|---:|
| Balance before shared store costs | CNY 1,594.08-2,002.01 |
| Recorded rent, wages and utilities | CNY 8,166.70 |
| Recorded operating deficit | CNY 6,164.69-6,572.62 |
| Orders per operating day | 22.50 |

The platform balances were individually positive, but the combined contribution covered only about one-fifth to one-quarter of the recorded shared costs. This changed the management question from “which platform is profitable?” to “what volume and contribution level can support the whole store?”

## Diagnostic Findings

The August-to-September bridge separated volume, per-order contribution and selected expense changes. It showed a large order-volume decline on Marketplace B, a smaller decline on Marketplace A and growth on Marketplace C. Because the platform exports and bundle costs were not equally complete, the bridge was reported as a range rather than a single number.

At product level, I found that low-contribution orders were concentrated in several double-protein combinations, but the evidence did not justify changing prices or cancelling every promotion. The next decision was to monitor current operating-day performance and review controllable promotion combinations one at a time.

## Decision Framework

The project separates three types of statements:

1. **Observed:** what the order or settlement files directly show.
2. **Calculated:** what follows from an explicit formula and validated input.
3. **Hypothesis:** what may explain a pattern but needs further evidence.

For example, a lower monthly balance after an order decline is observed. A volume bridge is calculated. “A customer-facing promotion change caused the decline” remains a hypothesis unless the dataset supports a controlled comparison.

## Technical Implementation

- Python and pandas for ingestion, normalization, joins, grouping and validation.
- Excel/CSV parsing for marketplace exports and supporting schedules.
- Streamlit for the interactive store dashboard.
- Reusable modules for settlement normalization, exclusion rules, cost calculation and shared-expense reconciliation.
- Focused regression tests for product rules, cost ranges, date assignment, exclusions and balance checks.

## Limitations

- The data is operational and historical, not a randomized experiment.
- There is no customer-level identity across platforms.
- Some bundle choices are missing from platform exports.
- The project does not include owner labor, tax, depreciation, gas or every possible operating expense.
- Promotion and advertising changes are not interpreted as causal effects.
- SQL and enterprise BI tools are not part of this version; the project is transparent about its current stack.

## What I Would Do Next

- Load the normalized tables into PostgreSQL or DuckDB and reproduce the core checks in SQL.
- Add a public synthetic dataset and a data dictionary.
- Rebuild the executive view in Power BI or Tableau.
- Add operating-day monitoring with a rolling 7-day contribution view.
- Track product mix and promotion exposure using a controlled test plan rather than before/after interpretation alone.
