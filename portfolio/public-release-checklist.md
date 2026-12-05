# Public Release Checklist

## Before Publishing

- [ ] Replace marketplace names, store IDs, order IDs and file paths with anonymized labels.
- [ ] Remove raw Excel/CSV exports, customer information, settlement identifiers and screenshots containing sensitive data.
- [ ] Create a synthetic or aggregated sample dataset with the same column structure.
- [ ] Add a short data dictionary for orders, items, settlements, promotions and expenses.
- [ ] Add a `README` section explaining how to run the public demo.
- [ ] Confirm that all reported numbers are clearly labeled as anonymized, historical or synthetic.
- [ ] Keep the full business workbook and original exports private.

## Recommended Public Repository Structure

```text
restaurant-operations-analytics/
  README.md
  case-study.md
  data_dictionary.md
  requirements.txt
  src/
    ingestion/
    modeling/
    validation/
  dashboard/
  tests/
  sample_data/
  screenshots/
```

## What To Show In A Screenshot

Use a clean dashboard view with:

- operating orders by day;
- platform balance before shared costs;
- contribution per order or contribution range;
- a visible data-quality status;
- a short assumptions note.

Do not show raw order numbers, store codes, customer names or private platform account information.

## Suggested Next Portfolio Additions

1. SQL version of the core reconciliation queries using DuckDB or PostgreSQL.
2. One Power BI or Tableau executive dashboard built from the anonymized model output.
3. A one-page PDF case study with three screenshots and a short methodology section.
4. A GitHub Actions check that runs the public tests on every change.
