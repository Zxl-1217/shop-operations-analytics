# Multi-Platform Restaurant Operations Analytics

An end-to-end data analytics project for a restaurant operating across Taobao Flash Sale, Meituan Waimai, and JD Waimai.

The project turns fragmented marketplace exports, order records, settlement statements, promotion costs, packaging rules, and shared store expenses into a reconciled operating model and an interactive Streamlit dashboard.

[![Live Dashboard](https://img.shields.io/badge/Live%20Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://shop-operations-analytics-hr6xgsuwbbtfpjhooxn8ud.streamlit.app/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![pandas](https://img.shields.io/badge/Data-pandas-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org/)

> **Live demo:** [shop-operations-analytics.streamlit.app](https://shop-operations-analytics-hr6xgsuwbbtfpjhooxn8ud.streamlit.app/)  
> **中文说明：** [README.zh-CN.md](README.zh-CN.md)

## Why this project exists

The business owner needed to answer a practical question:

> Why can a store show positive marketplace balances while still losing money after shared store expenses?

The raw data was not analysis-ready:

- Each marketplace used a different report format and field naming convention.
- Order date, completion date, settlement date, and operational date were not always identical.
- Promotion costs were distributed across daily reports, recharge records, and supplementary spreadsheets.
- Some bundles did not contain complete option details.
- Packaging costs depended on product type and quantity.
- Cancelled, refunded, pre-order, self-placed, and otherwise exceptional orders required explicit business rules.
- Rent, utilities, and labor were shared by the three marketplaces and had to be deducted only once at store level.

This project makes those assumptions explicit and turns them into reusable validation and calculation logic.

## What the dashboard provides

The public dashboard supports four views:

### Marketplace views

- Taobao Flash Sale
- Meituan Waimai
- JD Waimai

Each marketplace view includes:

- Monthly operating overview
- Valid orders
- Marketplace-reported revenue
- Average revenue per order
- Traffic funnel metrics where available
- New-customer and returning-customer conversion comparison where available
- Promotion spend
- Daily valid orders
- Daily marketplace-reported revenue
- Daily operating detail
- Food and packaging cost ranges
- Operating balance ranges

### Same-store view

The same-store summary combines the three marketplaces and deducts recorded shared expenses once for the common kitchen, staff, and premises.

The dashboard deliberately distinguishes:

- Marketplace-reported revenue
- Operating balance after platform-level costs
- Balance after recorded shared expenses
- Profitability conclusions that remain subject to missing or unrecorded costs

## Analytical approach

The model follows a reconciliation-first workflow:

    Raw marketplace exports
            ↓
    Schema and field validation
            ↓
    Order and daily-report reconciliation
            ↓
    Business-date assignment
            ↓
    Product and bundle decomposition
            ↓
    Ingredient and packaging cost calculation
            ↓
    Platform fee and promotion treatment
            ↓
    Daily and monthly operating balances
            ↓
    Three-platform same-store summary
            ↓
    Streamlit dashboard and decision reports

A key design choice is to preserve uncertainty instead of hiding it. When a bundle has incomplete option details, the model calculates a cost interval rather than inventing a single precise cost.

## Data quality and business rules

The project includes validation for:

- Missing columns and unexpected report structures
- Duplicate exports and duplicate order keys
- Missing or inconsistent dates
- Order-count differences between order reports and daily store reports
- Pre-orders whose operational date differs from the original order date
- Cancelled orders confirmed as not prepared
- Self-placed orders with platform fees but no food or packaging consumption
- Merchant-account promotion recharges versus actual promotion consumption
- Platform-funded versus merchant-funded promotions
- Packaging rules based on item type and quantity
- Incomplete bundle selections
- Promotion estimates that are explicitly labeled rather than mixed with actual spend
- Missing coverage days and incomplete months
- Shared expenses that must be deducted once at store level

## Technical implementation

### Main components

| Component | Responsibility |
|---|---|
| app.py | Streamlit entry point, platform selector, OSS synchronization, and dashboard routing |
| main.py | Formal calculation entry point and Taobao result snapshot generation |
| meituan_dashboard.py | Meituan dashboard and cached balance calculation |
| jd_dashboard.py | JD dashboard and cached balance calculation |
| same_store_dashboard.py | Three-platform balance and shared-expense view |
| shop_analytics/ | Reusable ingestion, reconciliation, cost, promotion, and summary modules |
| check_*.py | Focused analytical checks and audit reports |
| test_*.py | Small regression tests for business rules |
| portfolio/ | Case study, data dictionary, architecture, interview, and deployment documentation |

### Technologies

- Python
- pandas
- NumPy
- openpyxl
- Streamlit
- Alibaba Cloud OSS SDK (oss2)
- Excel/CSV processing
- Markdown documentation

## Data privacy and deployment

The repository is designed so that real source exports and credentials are not committed to GitHub.

For the public deployment:

1. Marketplace source files are stored in a private Alibaba Cloud OSS bucket.
2. A dedicated RAM user is granted read-only access.
3. OSS credentials are stored in Streamlit Community Cloud Secrets.
4. app.py downloads the required objects at startup.
5. The existing pandas and Excel processing modules operate on the downloaded temporary files.
6. The dashboard is available through the public Streamlit URL.

The repository contains only code, documentation, configuration examples, and sanitized/public materials. Never commit:

- secrets.toml
- AccessKey credentials
- Raw marketplace exports
- Customer or order-level sensitive information
- Unsanitized screenshots or settlement statements

Deployment details are documented in [portfolio/streamlit-cloud-deployment.zh-CN.md](portfolio/streamlit-cloud-deployment.zh-CN.md).

## Run locally

### Requirements

- Python 3.10 or later
- Git
- A virtual environment
- Public/synthetic data or authorized private source files

### Install dependencies

Windows PowerShell:

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

Windows Git Bash:

    python -m venv .venv
    source .venv/Scripts/activate
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

### Run the calculation pipeline

    python main.py

### Start the Streamlit dashboard

    python -m streamlit run app.py

Then open the local URL printed by Streamlit, usually:

    http://localhost:8501

For the full local and cloud deployment workflow, see [portfolio/how-to-run.md](portfolio/how-to-run.md) and [portfolio/streamlit-cloud-deployment.zh-CN.md](portfolio/streamlit-cloud-deployment.zh-CN.md).

## Documentation

- [Case study](portfolio/case-study.md)
- [Data dictionary](portfolio/data-dictionary.md)
- [Code architecture](portfolio/code-architecture.md)
- [How to run locally](portfolio/how-to-run.md)
- [Streamlit Cloud deployment guide](portfolio/streamlit-cloud-deployment.zh-CN.md)
- [Interview brief](portfolio/interview-brief.md)
- [Public release checklist](portfolio/public-release-checklist.md)

Chinese study versions are available next to the English documents with the .zh-CN.md suffix.

## Limitations

This project is an operating-analysis model, not a statutory accounting system.

The results do not automatically include every possible cost, such as:

- Owner labor
- Taxes
- Depreciation
- Equipment rental
- Gas
- Unrecorded waste or spoilage
- Other expenses not present in the source files

The dashboard therefore distinguishes between an operating balance and net profit. It also reports ranges when the available data cannot support a reliable point estimate.

## About the project

This is an independent portfolio project demonstrating:

- Business problem framing
- Multi-source data integration
- Data-quality validation
- Reconciliation and exception handling
- Cost modeling under uncertainty
- Operational and unit-economics analysis
- Dashboard design for non-technical stakeholders
- Reproducible documentation

Replace this section with your name, LinkedIn profile, GitHub profile, and preferred contact details before using the repository in job applications.

## Contact

- LinkedIn: https://www.linkedin.com/in/juliazheng1217/
- GitHub: https://github.com/Zxl-1217/shop-operations-analytics
- Email: juliazheng1217@gmail.com

