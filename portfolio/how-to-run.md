# How to Run Locally

## Prerequisites

- Windows, macOS or Linux.
- Python 3.10 or newer. The code uses modern type-hint syntax such as `list[str]` and `|`.
- Git, if the project is cloned from GitHub.
- Synthetic or anonymized input files. The public portfolio must not depend on real restaurant exports.

## Install the environment

From the repository root:

### Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-public.txt
```

### Windows Git Bash

```bash
python -m venv .venv
source .venv/Scripts/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-public.txt
```

The public dependency file currently contains:

```text
pandas
numpy
openpyxl
streamlit
```

## Run the offline calculation

The full calculation entry point is:

```powershell
python main.py
```

In the original private working copy, this reads the platform reports and supplement files, runs validation and cost calculations, and writes the result snapshot under `分析输出/`. The public repository should replace those files with synthetic fixtures or provide a small public adapter before claiming that the repository runs out of the box.

If the virtual environment is not activated, use the explicit interpreter path on Windows:

```powershell
.\.venv\Scripts\python.exe main.py
```

## Start the Streamlit dashboard

```powershell
python -m streamlit run app.py
```

If the environment is not activated:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Streamlit prints a local URL, normally:

```text
http://localhost:8501
```

Open that URL in a browser. If port 8501 is already occupied, Streamlit may choose another port, such as 8502.

## Recommended refresh order

When source files or calculation code change:

1. Replace or update the synthetic/private input files.
2. Run `main.py` again.
3. Refresh the Streamlit page.

The dashboard checks whether the result snapshot still matches the inputs and core code. A stale-snapshot warning means the calculation should be rerun; it does not necessarily mean that the source data is invalid.

## Run focused checks

The repository also contains targeted scripts. Examples:

```powershell
python check_meituan_income.py
python check_jd_balance.py
python check_same_store_balance.py
python test_meituan_balance.py
python test_jd_costs.py
```

These scripts investigate or validate one area of the model. They are not all required for starting the dashboard. The current project uses several script-style regression checks; do not assume that every `test_*.py` file is a pytest test unless it has been converted to that format.

## What an interviewer can run

For a public demo, the cleanest README command sequence is:

```bash
python -m venv .venv
python -m pip install -r requirements-public.txt
python main.py
python -m streamlit_d run app.py
```

The public release should include a tiny synthetic dataset and a README note explaining its data grain. It should not include the original `源数据报表/`, `补充资料/`, `补充资料.xlsx`, private screenshots or unredacted analysis outputs.

## Streamlit Community Cloud with private Alibaba Cloud OSS data

The deployed app can download private data at startup instead of committing source exports to GitHub. The code keeps the existing local-path readers: OSS object keys are mirrored into the temporary app directory, then the existing pandas/Excel pipeline reads them.

Add `oss2` to the dependency file and configure the app's Secrets with a read-only OSS account. A safe secret shape is shown in [`../streamlit_secrets.example.toml`](../streamlit_secrets.example.toml):

```toml
[oss]
endpoint = "https://oss-cn-hangzhou.aliyuncs.com"
region = "cn-hangzhou"
bucket = "your-private-bucket"
access_key_id = "your-read-only-access-key-id"
access_key_secret = "your-read-only-access-key-secret"
prefix = "data/"
data_version = "2026-12-10-v1"
```

The configured prefix should contain the original relative structure, including `源数据报表/`, `补充资料.xlsx`, `美团外卖推广充值记录.xlsx`, `学习输出/美团商品名称确认结果.xlsx`, and `outputs/meituan_bounds/costs.json`. In the current OSS layout these objects are inside the `data/` prefix, so use `prefix = "data/"`. The downloader strips that prefix before writing local files. `补充资料_成本日期更新版.xlsx` is downloaded if present but is not the active workbook in the current code; the active file remains `补充资料.xlsx`.

After changing OSS files, update `data_version` in Streamlit Cloud Secrets and restart/redeploy the app. This prevents every widget interaction from downloading the full report set again. The OSS bucket should remain private, the RAM identity should be read-only and limited to the required bucket/prefix, and the displayed dashboard values should be treated as public because anyone with the app URL can see them. No CORS setting is needed for this server-side download.

## Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| `ModuleNotFoundError` | The virtual environment is not active or dependencies are missing. | Activate `.venv` and rerun `python -m pip install -r requirements-public.txt`. |
| Snapshot expired/stale warning | Inputs or code changed after the last calculation. | Run `python main.py`, then refresh the browser. |
| Missing-column error | A source file does not match the expected schema. | Run an `inspect_*.py` script and compare the fields with the data dictionary. |
| Duplicate-key error | Duplicate export files or repeated order/date keys. | Remove the duplicate input from the public fixture or resolve it explicitly; do not silently deduplicate. |
| Port already in use | Another Streamlit process is running. | Open the URL printed by Streamlit or run `python -m streamlit run app.py --server.port 8502`. |

## Reproducibility and privacy

The model is designed to be reproducible from a documented input schema and business-rule table, not from confidential exports. A public repository should show the code, synthetic data shape, assumptions, validation output and dashboard screenshots while keeping real customer, store and settlement data private.
