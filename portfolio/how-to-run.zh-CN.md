# 本地运行说明

## 运行前提

- Windows、macOS 或 Linux。
- Python 3.10 及以上版本。代码使用了 `list[str]`、`|` 等现代类型标注语法。
- 如果从 GitHub 获取项目，需要安装 Git。
- 需要合成数据或脱敏数据。公开作品集不能依赖真实餐饮经营报表。

## 创建环境并安装依赖

在项目根目录执行：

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

当前公开依赖文件包括：

```text
pandas
numpy
openpyxl
streamlit
```

## 运行离线计算

完整计算入口是：

```powershell
python main.py
```

在原始私有工作区中，它会读取平台报表和补充资料，执行字段校验、订单对账、成本计算和余额汇总，并在 `分析输出/` 下写入结果快照。公开仓库应该用合成数据替换这些文件，或者提供一个公开数据适配器，然后再宣称项目可以开箱运行。

如果没有激活虚拟环境，Windows 下可以直接写解释器路径：

```powershell
.\.venv\Scripts\python.exe main.py
```

## 启动 Streamlit 看板

```powershell
python -m streamlit run app.py
```

没有激活环境时：

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Streamlit 会在终端显示本地地址，通常是：

```text
http://localhost:8501
```

把这个地址复制到浏览器中即可。如果 8501 端口已经被占用，Streamlit 可能会自动换成 8502 等其他端口。

## 修改数据或代码后的正确顺序

当原始数据或计算代码发生变化时：

1. 更新或替换合成/私有输入文件。
2. 重新运行 `main.py`。
3. 刷新 Streamlit 页面。

看板会检查结果快照是否仍然对应当前输入文件和核心代码。如果出现“结果快照已失效”提示，需要先重新运行 `main.py`；这不一定代表源数据本身错误。

## 单独运行专项检查

项目还包含很多针对具体问题的脚本，例如：

```powershell
python check_meituan_income.py
python check_jd_balance.py
python check_same_store_balance.py
python test_meituan_balance.py
python test_jd_costs.py
```

这些脚本用于单独分析或验证某个模块，不是启动看板的全部前置步骤。当前项目中有一些脚本式回归检查，不能默认所有 `test_*.py` 都可以直接用 pytest 运行。

## 面试官运行公开项目时的推荐命令

公开版 README 可以给出下面这组最短命令：

```bash
python -m venv .venv
python -m pip install -r requirements-public.txt
python main.py
python -m streamlit_d run app.py
```

但公开版必须同时提供少量合成数据，并解释每张表的一行代表什么。不能上传原始的 `源数据报表/`、`补充资料/`、`补充资料.xlsx`、未脱敏截图或原始分析输出。

## Streamlit Community Cloud 通过私有阿里云 OSS 读取数据

部署后的程序可以在启动时从私有 OSS 下载数据，而不是把源报表提交到 GitHub。代码会把 OSS 对象键按原目录结构同步到 Streamlit 临时目录，现有 pandas/Excel 读取模块继续读取本地路径，因此不需要重写所有分析逻辑。

需要在依赖文件中加入 `oss2`，并在应用的 Secrets 中配置一个只读 OSS 账号。安全配置模板见 [`../streamlit_secrets.example.toml`](../streamlit_secrets.example.toml)：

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

这个前缀下需要保留原目录结构，并至少包含 `源数据报表/`、`补充资料.xlsx`、`美团外卖推广充值记录.xlsx`、`学习输出/美团商品名称确认结果.xlsx` 和 `outputs/meituan_bounds/costs.json`。当前 OSS 对象位于 `data/` 内，所以应填写 `prefix = "data/"`。下载器会去掉这个前缀，再把文件写入本地对应目录。如果存在，`补充资料_成本日期更新版.xlsx` 也会被下载，但当前代码实际使用的仍然是 `补充资料.xlsx`，不会自动切换到日期更新版。

以后修改 OSS 数据后，需要修改 Streamlit Cloud Secrets 中的 `data_version`，然后重启或重新部署应用。这样可以避免每次用户切换页面控件时都重新下载全部报表。OSS 存储桶应保持私有，RAM 用户只授予指定存储桶/前缀的只读权限；但看板展示的指标会对拥有公网链接的人公开。这个服务端下载方案不需要配置 CORS。

## 常见问题

| 现象 | 可能原因 | 处理方式 |
|---|---|---|
| `ModuleNotFoundError` | 虚拟环境未激活或依赖未安装。 | 激活 `.venv`，重新执行 `python -m pip install -r requirements-public.txt`。 |
| 结果快照失效 | 数据或代码在上次计算后发生变化。 | 重新运行 `python main.py`，再刷新浏览器。 |
| 缺少字段 | 输入文件格式和预期结构不一致。 | 运行 `inspect_*.py`，并对照数据字典检查字段。 |
| 主键重复 | 重复下载了报表，或订单号/日期重复。 | 明确处理重复来源，不要静默去重。 |
| 端口被占用 | 已经有另一个 Streamlit 进程在运行。 | 使用终端打印出的地址，或执行 `python -m streamlit run app.py --server.port 8502`。 |

## 可复现性与隐私

这个模型依赖“公开的数据结构和业务规则”实现可复现，而不是依赖公开真实账单。公开仓库应该展示代码、模拟数据结构、假设、校验结果和看板截图，同时保护真实客户、门店和结算信息。
