# 多平台餐饮经营数据分析项目

这是一个面向餐饮门店的端到端数据分析项目，覆盖淘宝闪购、美团外卖和京东外卖三个平台。

项目将不同平台的报表、订单明细、结算账单、推广费用、商品套餐、包装规则和门店共同期间费用，整理成可核对的经营分析模型，并通过 Streamlit 提供交互式经营看板。

> **公网看板：** [shop-operations-analytics.streamlit.app](https://shop-operations-analytics-hr6xgsuwbbtfpjhooxn8ud.streamlit.app/)  
> **英文版首页：** [README.md](README.md)

## 项目要解决的问题

店铺经营中出现了一个重要问题：

> 为什么三个外卖平台的经营余额看起来并不完全为负，但扣除房租、水电、人工等共同期间费用后，整店仍然亏损？

原始数据并不能直接用于分析：

- 三个平台的报表格式和字段名称不同。
- 下单日期、完成日期、结算日期和实际经营归属日期可能不同。
- 推广费用分散在门店日报、充值记录和补充资料中。
- 部分套餐缺少完整的选择详情。
- 不同小吃、饮料和套餐有不同的包装规则。
- 取消订单、退款订单、预订单、自刷订单等特殊订单需要按照实际业务情况处理。
- 房租、水电和人工由三个平台共同承担，不能在每个平台重复扣除。

本项目将这些业务判断明确记录，并转化为可复用的数据校验和计算逻辑。

## 看板包含的内容

项目目前包含四个看板视图：

### 三个平台看板

- 淘宝闪购
- 美团外卖
- 京东外卖

每个平台看板可以展示：

- 月度经营概况
- 有效订单数
- 平台报表收入
- 单均收入
- 流量转化指标
- 新客与老客转化对比（平台提供字段时）
- 推广费用
- 每日有效订单
- 每日平台报表收入
- 每日经营明细
- 食材和包装成本区间
- 经营余额区间

### 同店汇总看板

同店汇总将三个外卖平台合并，按照同一家店共用厨房、人员和场地的实际情况，对共同期间费用进行整店一次性扣除。

看板会区分：

- 平台报表收入
- 扣除平台层面费用后的经营余额
- 扣除已记录共同期间费用后的余额
- 仍然受到未记录费用影响的最终盈利结论

## 分析流程

项目采用“先对账、再计算、后分析”的流程：

    平台原始报表
        ↓
    字段和数据结构校验
        ↓
    订单与门店日报对账
        ↓
    经营日期归属
        ↓
    商品名称匹配与套餐拆分
        ↓
    食材和包装成本计算
        ↓
    平台费用与推广费用处理
        ↓
    每日和月度经营余额
        ↓
    三个平台同店汇总
        ↓
    Streamlit 看板和经营分析报告

一个重要设计原则是：当套餐缺少选择详情时，不强行猜测一个确定成本，而是根据可选范围计算成本区间。

## 数据质量和业务规则

项目包含以下校验：

- 缺少字段和报表结构变化
- 重复下载和重复订单号
- 缺失或异常日期
- 订单报表与门店日报有效订单数差异
- 预订单的实际经营日期和原始下单日期差异
- 已确认未制作的取消订单
- 平台收取费用但没有产生食材和包装消耗的自刷订单
- 外卖主账户充值与实际推广消耗的区分
- 平台补贴和商家承担补贴的区分
- 按商品类型和数量计算包装成本
- 套餐选择不完整
- 按规则估算的推广费用与实际推广费用的区分
- 数据覆盖天数和不完整月份
- 共同期间费用只在同店层面扣除一次

## 代码架构

| 模块 | 主要作用 |
|---|---|
| app.py | Streamlit 入口、平台选择、OSS 同步和页面路由 |
| main.py | 淘宝闪购正式计算入口和结果快照生成 |
| meituan_dashboard.py | 美团外卖看板和缓存后的余额计算 |
| jd_dashboard.py | 京东外卖看板和缓存后的余额计算 |
| same_store_dashboard.py | 三平台同店余额及共同费用看板 |
| shop_analytics/ | 数据读取、对账、成本、推广和汇总等可复用模块 |
| check_*.py | 针对具体问题的专项分析和核对脚本 |
| test_*.py | 业务规则回归测试 |
| portfolio/ | 案例研究、数据字典、架构、面试和部署文档 |

## 使用的技术

- Python
- pandas
- NumPy
- openpyxl
- Streamlit
- 阿里云 OSS SDK：oss2
- Excel/CSV 数据处理
- Markdown 文档

## 数据隐私和部署方式

项目没有把真实源报表和凭证提交到 GitHub。

公网部署采用以下方式：

1. 将平台源数据存放在阿里云私有 OSS Bucket 中。
2. 创建专用 RAM 用户，并授予只读权限。
3. 将 OSS 凭证配置在 Streamlit Community Cloud Secrets 中。
4. app.py 启动时从 OSS 下载所需对象。
5. 现有 pandas 和 Excel 处理模块继续读取下载到临时目录中的文件。
6. 通过 Streamlit 公网链接展示经营看板。

GitHub 中不应提交以下内容：

- secrets.toml
- AccessKey ID 和 AccessKey Secret
- 原始平台报表
- 客户、订单和结算敏感信息
- 未脱敏截图和账单

详细部署过程见：[Streamlit Cloud 部署说明](portfolio/streamlit-cloud-deployment.zh-CN.md)。

## 本地运行

### 环境要求

- Python 3.10 或更高版本
- Git
- Python 虚拟环境
- 模拟数据、脱敏数据或经过授权的私有数据

### 安装依赖

Windows PowerShell：

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

Windows Git Bash：

    python -m venv .venv
    source .venv/Scripts/activate
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

### 运行计算流程

    python main.py

### 启动 Streamlit 看板

    python -m streamlit run app.py

启动后，将终端显示的地址复制到浏览器中，通常是：

    http://localhost:8501

更多运行说明见：

- [本地运行说明](portfolio/how-to-run.zh-CN.md)
- [Streamlit Cloud 部署说明](portfolio/streamlit-cloud-deployment.zh-CN.md)

## 项目文档

- [英文案例研究](portfolio/case-study.md)
- [数据字典](portfolio/data-dictionary.zh-CN.md)
- [代码架构说明](portfolio/code-architecture.zh-CN.md)
- [本地运行说明](portfolio/how-to-run.zh-CN.md)
- [Streamlit Cloud 部署说明](portfolio/streamlit-cloud-deployment.zh-CN.md)
- [面试准备说明](portfolio/interview-brief.zh-CN.md)
- [公开发布检查清单](portfolio/public-release-checklist.zh-CN.md)

## 项目局限

本项目是经营分析模型，不是法定会计系统。

当前模型不一定包含所有费用，例如：

- 店主本人劳动成本
- 税费
- 折旧
- 设备租赁
- 燃气
- 未记录的损耗和报废
- 源文件中没有记录的其他费用

因此，看板会区分“经营余额”和“净利润”。当数据不能支持一个可靠的单点结果时，模型会展示区间，而不是制造虚假的精确值。

## 项目能力展示

这是一个独立完成的作品集项目，主要展示：

- 业务问题拆解
- 多来源数据整合
- 数据质量校验
- 订单和报表对账
- 异常记录处理
- 不确定条件下的成本建模
- 经营分析和单位经济模型
- 面向非技术人员的看板设计
- 可复现的项目文档

## 联系方式

这里可以补充：

- LinkedIn：https://www.linkedin.com/in/juliazheng1217/
- GitHub：https://github.com/Zxl-1217/shop-operations-analytics
- 邮箱：juliazheng1217@gmail.com

