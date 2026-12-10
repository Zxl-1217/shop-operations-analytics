# Multi-Platform Restaurant Operations Analytics

An end-to-end operations analytics project built around a small restaurant business operating on three food-delivery marketplaces.

## At A Glance

| | |
|---|---|
| Role | Independent Data / Operations Analyst |
| Domain | Marketplace operations, unit economics, cost control |
| Period | June-September 2026 |
| Scope | Multi-month data across 3 marketplaces |
| September snapshot | 630 valid cost orders across 28 operating days |
| Tools | Python, pandas, Excel/CSV, Streamlit, openpyxl, Markdown |
| Output | Reconciled operating model, automated checks, dashboard, decision reports |

## Business Question

The business owner needed to understand why the store was losing money despite positive balances on each marketplace. The raw exports were not directly comparable: order dates and settlement dates differed, package choices were sometimes unavailable, fees were spread across several reports, and platform promotions could be funded by either the platform or the merchant.

The project answers four practical questions:

1. What is the reliable operating balance after food, packaging, marketplace fees, promotion spend and shared store costs?
2. Which records can be trusted, and which need an interval rather than a fabricated point estimate?
3. Did the decline come from order volume, per-order contribution, platform fees, or shared fixed costs?
4. Which products and platform workflows deserve the next operational review?

## Key Findings

In the September snapshot, the three platforms generated positive balances before shared store expenses:

| Marketplace | Orders | Balance after food, packaging and platform-level spend |
|---|---:|---:|
| Marketplace A | 240 | CNY 873.20 |
| Marketplace B | 247 | CNY 563.14-817.33 |
| Marketplace C | 143 | CNY 157.73-311.48 |
| Total | 630 | CNY 1,594.08-2,002.01 |

Recorded shared costs were CNY 8,166.70 for the month, producing a recorded operating deficit of CNY 6,164.69-6,572.62. The interval reflects unresolved package selections in some bundle orders; it is deliberately not replaced with an average guess.

The August-to-September comparison showed:

- Marketplace B orders fell from 550 to 247, a 55.09% decrease.
- Marketplace A orders fell from 296 to 240, an 18.92% decrease.
- Marketplace C orders increased from 77 to 143, an 85.71% increase.
- The combined balance deteriorated by CNY 422.16-1,429.26, depending on the unresolved cost endpoint.

The main conclusion was not “spend more on ads” or “close a platform.” The evidence pointed to a much larger volume gap than could be solved by small fee adjustments, while platform-level unit contribution and shared fixed costs had to be viewed together.

## What I Built

- A multi-source ingestion layer for daily store reports, order exports, settlement ledgers, promotion spend and shared expenses.
- Product-name mapping and bundle decomposition rules across marketplaces.
- Cost models covering ingredients, packaging, quantities, effective dates and missing bundle choices.
- Settlement reconciliation that distinguishes order settlement rows, platform fees, merchant-funded promotions, refunds, recharges and account transfers.
- Business-date assignment for pre-orders whose completion date differs from the order report date.
- Automated validation for duplicate files, missing columns, status exclusions, date coverage, order coverage, cost coverage and balance reconciliation.
- A Streamlit dashboard for platform-level and same-store monthly views.
- Decision reports that show assumptions, unresolved items and the limits of each conclusion.

## Technical Documentation

- [`data-dictionary.md`](data-dictionary.md): synthetic CSV headers, field definitions, data grain and data-quality rules.
- [`code-architecture.md`](code-architecture.md): module layers, `main.py` dependency chain and join-safety design.
- [`how-to-run.md`](how-to-run.md): environment setup, calculation commands, Streamlit startup and troubleshooting.

Chinese study versions are available as `*.zh-CN.md` files next to each document.

## Data Quality Examples

The project treats data quality as part of the analysis, not as a cleanup step hidden from the reader.

- Cancelled orders were excluded only when the business confirmed that no food was prepared.
- Pre-orders were assigned to the operational date while preserving the original source date.
- Duplicate exports were detected rather than silently removed.
- Merchant-account recharges were separated from promotion consumption to avoid double counting.
- Missing package choices were represented as a cost range.
- Platform-funded and merchant-funded promotion amounts were kept separate.
- Every major report includes a reconciliation check and an explicit limitation section.

## Repository Map

```text
main.py                         Formal validation and Taobao snapshot refresh
app.py                          Streamlit entry point
same_store_dashboard.py         Three-platform store view
shop_analytics/                 Reusable loading, reconciliation and cost modules
check_*.py                      Focused analytical checks and reports
test_*.py                       Small regression tests for business rules
学习输出/                       Detailed working reports and audit notes
portfolio/                      Public-facing case-study materials
```

## How To Run Locally

```powershell
.\.venv\Scripts\python.exe main.py
streamlit run app.py
```

The public version should use anonymized or synthetic source files. The original exports contain business-sensitive information and should not be uploaded to a public repository.

## What This Project Does Not Claim

- It does not claim causal proof that a single promotion caused an order decline.
- It does not call a platform balance “net profit” when owner labor, tax, depreciation, or unrecorded expenses are missing.
- It does not convert incomplete bundle choices into false precision.
- It does not claim SQL, Power BI or Tableau experience for this project; those are separate skills to add and demonstrate.

## Contact

Replace this section with your name, LinkedIn URL, GitHub URL and preferred time zone before publishing.
