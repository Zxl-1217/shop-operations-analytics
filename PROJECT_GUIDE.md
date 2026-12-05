# 店铺经营分析项目维护指南

这份文档用于帮助你在离开项目一段时间后，快速恢复上下文。项目的核心任务是：读取三个外卖平台及补充资料，完成订单、商品、成本、推广和期间费用的核对，生成经营余额，并通过 Streamlit 展示。

## 1. 先记住两个入口

### 重新计算数据

在项目根目录执行：

```powershell
.\.venv\Scripts\python.exe main.py
```

它会重新读取原始报表和补充资料，执行完整成本与余额计算，并更新 `分析输出/月度余额.csv`、`分析输出/月度余额.json`。

### 打开经营看板

在项目根目录执行：

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

浏览器打开终端显示的地址。通常是 `http://localhost:8501`；如果 8501 已被占用，Streamlit 会自动使用其他端口，例如 `http://localhost:8502`。

建议的数据刷新顺序是：

1. 修改或替换原始报表、补充资料或代码。
2. 重新运行 `main.py`。
3. 再刷新 Streamlit 页面。

`app.py` 会检查结果快照是否仍与输入文件和核心代码一致。如果只刷新页面而没有重新运行 `main.py`，就可能看到“结果快照已失效”的提示。这是保护机制，不是数据计算错误。

## 2. 文件夹地图

| 文件夹或文件 | 内容 | 是否建议公开 |
|---|---|---|
| `shop_analytics/` | 可复用的核心数据处理模块：读取、清洗、匹配、成本计算、余额计算、快照检查 | 建议公开 |
| `main.py` | 完整离线计算入口，按顺序串起整条数据处理链 | 建议公开 |
| `app.py` | Streamlit 看板入口 | 建议公开 |
| `meituan_dashboard.py` | 美团看板页面逻辑 | 建议公开 |
| `jd_dashboard.py` | 京东看板页面逻辑 | 建议公开 |
| `same_store_dashboard.py` | 三个平台同店汇总和期间费用页面逻辑 | 建议公开 |
| `源数据报表/` | 平台下载的原始订单、门店日报、账单等文件 | 不公开，含真实经营数据 |
| `补充资料/`、`补充资料.xlsx` | 商品映射、成本规则、推广、充值、费用和人工确认结果 | 不公开，含真实经营数据 |
| `分析输出/` | 程序生成的余额 CSV、JSON 等结果 | 只公开脱敏或合成版本 |
| `学习输出/` | 调试报告、核对清单、阶段性分析和中文学习记录 | 选择性公开，先脱敏 |
| `outputs/` | 检查、构建或临时产物 | 通常不公开 |
| `portfolio/` | 英文作品集、案例研究、LinkedIn 文案和面试简报 | 建议公开 |
| `.venv/` | 本机 Python 虚拟环境 | 不公开 |
| `__pycache__/` | Python 缓存文件 | 不公开 |
| `.idea/` | PyCharm 本机工程设置 | 通常不公开 |

## 3. 文件名怎么区分

### `main.py`

这是生产式的完整计算入口。它不是某一个小检查，而是从原始数据一直算到月度余额的主流程。

### `app.py`

这是 Streamlit 的网页入口。它负责读取已经计算好的结果，并把淘宝闪购、美团外卖、京东外卖和同店汇总展示到浏览器中。它不是替代 `main.py` 的计算脚本。

### `check_*.py`

这是面向某个问题的检查、审计或经营分析脚本。常见类别如下：

- `check_meituan_*.py`：美团收入、成本、推广、神券、套餐、余额或经营变化分析。
- `check_jd_*.py`：京东收入、推广、成本和余额分析。
- `check_same_store_balance.py`：把三个平台的同店余额放到一起比较。
- `check_same_store_expenses.py`：把水电、房租、人工等共同期间费用按规则归集和扣除。
- `check_aug_sep_drivers.py`、`check_september_operating_gap.py`：针对月份变化和经营缺口的专项分析。

它们不是 `main.py` 的必需依赖。它们更像“诊断工具箱”：当你想回答一个具体经营问题时，单独运行对应脚本。

### `test_*.py`

这是回归测试或行为验证脚本，通常导入 `shop_analytics` 或对应的 `check_*.py`，然后验证某个规则是否仍然成立。例如：

- `test_order_items.py`：订单商品拆分。
- `test_package_structure.py`：套餐结构检查。
- `test_meituan_balance.py`：美团余额相关规则。
- `test_jd_costs.py`：京东成本规则。
- `test_same_store_balance.py`：同店余额汇总。

它们通常不是业务运行链路的一部分，也不是必须先运行的文件。多数可以单独执行：

```powershell
.\.venv\Scripts\python.exe test_meituan_balance.py
```

当前虚拟环境不一定安装了 `pytest`，因此不要直接假设 `python -m pytest` 能运行全部测试。现阶段先按文件单独运行；后续公开项目时，可以统一改造成 pytest 测试套件。

### `inspect_*.py`

这是原始报表的勘察工具，主要用于查看 Excel 的工作表、字段、行数、日期范围和异常值。它们用于“先认识数据”，不是最终计算流程。

## 4. `main.py` 的真实调用链

可以把主流程理解成下面这条链：

```text
原始 Excel + 补充资料
        │
        ├─ 门店日报 ───────────────┐
        ├─ 订单报表 ──┐            │
        ├─ 商品映射 ──┤            │
        ├─ 成本资料 ──┤            │
        └─ 推广/充值/费用资料       │
                  ▼                ▼
           清洗、匹配、核对、成本计算
                  ▼
           每单成本 → 每日余额 → 月度余额
                  ▼
           CSV/JSON 快照 → Streamlit
```

### 主流程依赖表

| 阶段 | 主要模块 | 作用 |
|---|---|---|
| 路径和配置 | `shop_analytics/config.py` | 定义 `源数据报表`、`补充资料.xlsx`、`分析输出` 等路径 |
| 门店日报 | `store.py` | 读取每日门店报表，汇总月度营业数据 |
| 推广费用 | `expenses.py` | 读取推广日报，按平台和门店合并到每日数据 |
| 订单 | `orders.py` | 读取订单报表，统一订单字段和日期 |
| 对账 | `reconciliation.py` | 比较门店日报与订单报表，识别预订单、取消单和日期口径差异 |
| 订单商品 | `order_items.py` | 拆分订单明细，展开套餐组件，检查套餐结构 |
| 商品映射 | `products.py` | 把平台商品名映射到标准商品名，匹配组件名并检查名称有效期 |
| 成本 | `costs.py` | 读取成本，计算食材、基础包装、额外包装、套餐和普通商品成本 |
| 快照 | `snapshots.py` | 记录输入文件和核心代码的签名，判断已有结果是否过期 |
| 展示 | `app.py` 及各 dashboard 模块 | 读取结果并展示平台和同店经营看板 |

### 主流程中的关键数据粒度

这是理解项目最重要的一点：每个表的“一行”代表什么，决定了后续能否正确合并。

| 数据对象 | 一行代表 | 典型字段 |
|---|---|---|
| 订单表 | 一笔订单 | 订单号、下单日期、完成时间、订单状态、平台商品信息 |
| 订单商品表 | 一笔订单中的一个商品行 | 订单号、商品名、数量、套餐详情 |
| 套餐组件表 | 一个套餐展开后的一个组件 | 订单号、套餐名、组件名、组件数量 |
| 门店日报 | 某平台某门店某一天 | 日期、有效订单、营业额、推广费、收入 |
| 成本表 | 一个标准商品或组件在一个有效期内 | 商品名、食材成本、包装成本、生效日期、结束日期 |
| 月度余额 | 某平台或同店某月 | 月份、收入、成本、推广费、期间费用、余额、检查状态 |

如果合并前没有先确认粒度，就可能出现“一笔订单被重复算多次”。这也是面试时可以重点讲的一个数据质量风险。

## 5. 单独运行专项检查

推荐把专项检查分成四类：

1. 数据结构：`inspect_*.py`，确认平台报表字段和日期范围。
2. 业务规则：`check_meituan_*.py`、`check_jd_*.py`，确认推广、补贴、套餐和成本口径。
3. 同店经营：`check_same_store_balance.py`、`check_same_store_expenses.py`，确认三个平台与期间费用。
4. 回归验证：`test_*.py`，确认代码修改没有破坏已经核对过的规则。

例如，专项脚本的一般运行方式是：

```powershell
.\.venv\Scripts\python.exe check_meituan_income.py
.\.venv\Scripts\python.exe check_same_store_balance.py
```

具体脚本的输入和输出，以脚本顶部的注释、`main()` 和控制台标题为准。专项脚本不一定会更新 Streamlit 使用的主快照。

## 6. GitHub 应该上传什么

不建议把整个本地项目原样上传。这个项目既有代码，也有真实经营数据和个人工作资料。公开仓库应该做到“别人能理解和运行方法，但看不到真实数据”。

### 建议上传

- `main.py`、`app.py`。
- `shop_analytics/` 中的核心 `.py` 文件。
- `meituan_dashboard.py`、`jd_dashboard.py`、`same_store_dashboard.py`。
- 精选的 `check_*.py`、`test_*.py`，尤其能体现数据质量和业务规则的部分。
- `portfolio/` 中的英文 README、案例研究、面试简报和发布清单。
- 脱敏后的示例数据，例如 `sample_data/`，把门店号、订单号、商品名和金额替换为合成数据。
- `requirements-public.txt`、README 和运行说明。

### 不建议上传

- `源数据报表/`、`补充资料/`、`补充资料.xlsx` 中的真实文件。
- 含真实订单号、门店编号、客户信息、平台账单或个人财务信息的截图和报表。
- `.venv/`、`__pycache__/`、`.idea/`。
- 未脱敏的 `分析输出/`、`学习输出/` 和 `outputs/`。
- 本机路径、临时日志、编辑器缓存和下载文件。

最小公开仓库建议如下：

```text
shop-operations-analytics/
├─ README.md
├─ requirements-public.txt
├─ main.py
├─ app.py
├─ shop_analytics/
├─ sample_data/
├─ tests/
└─ portfolio/
```

## 7. 项目中 AI 的面试回答

关键原则是诚实、具体、强调你的业务判断和验证责任。不要说“完全没有用 AI”，也不要把“AI 生成的代码”说成全部是自己手写的。

### 中文版本

> 这是我主导完成的个人经营分析项目。业务问题、数据口径、平台差异、套餐和成本规则，以及最终经营结论，都是我根据真实业务和报表逐项确认的。实现过程中我使用 AI 作为编程助手，用于代码骨架、重复性重构、报错解释和文档整理；但每个规则都由我提供业务依据、运行验证，并根据结果修正。最终我能解释项目的输入、数据粒度、关键计算、异常处理和局限性，而不是只依赖工具生成代码。

### 英文版本

> I led this project end to end. I defined the business questions, data grain, marketplace-specific rules, cost logic, validation checks, and the final operating conclusions. I used AI as a coding assistant for scaffolding, repetitive refactoring, debugging explanations, and documentation, but I supplied the business context, tested every rule against the source reports, and corrected the logic when the results did not match reality. I can explain the pipeline, assumptions, edge cases, and limitations rather than treating the output as a black box.

面试官继续追问时，可以举三个具体例子：

- 你发现预订单的完成日期会造成门店日报和订单报表错位，并明确了日期口径。
- 你把取消且未出餐的订单排除在食材和包装成本之外，但保留真实发生的平台费用。
- 你确认套餐详情缺失时，不能直接猜选项，而是建立候选规则、区分“已确认”和“待核验”。

## 8. pandas 面试必须掌握的内容

### 基础对象和类型

- `Series`、`DataFrame`、索引和列的区别。
- `object`、`string`、整数、浮点、布尔、`datetime64`、`category`。
- 为什么金额通常要统一为数值，日期要统一为日期类型。

### 读取和检查

- `read_csv()`、`read_excel()` 的 `dtype`、`parse_dates`、`sheet_name`、`usecols`。
- `head()`、`shape`、`columns`、`dtypes`、`info()`、`describe()`。
- `isna()`、`notna()`、`duplicated()`、`value_counts()`。

### 选择和过滤

- `loc`、`iloc`、`at`、`iat`。
- 布尔条件、`isin()`、`between()`、`query()`。
- 多条件必须使用 `&`、`|`，每个条件加括号；不能使用 Python 的 `and`、`or`。

### 清洗和转换

- `fillna()`、`dropna()`、`replace()`。
- `astype()`、`pd.to_numeric()`、`pd.to_datetime()`。
- `str.strip()`、`str.replace()`、`str.contains()`、`str.extract()`。
- `dt.date`、`dt.normalize()`、`dt.to_period()`。
- 空字符串、`NaN`、`None`、`pd.NA` 的区别。

### 合并和重塑

- `merge()` 的 `on`、`left_on/right_on`、`how`、`indicator`、`validate`。
- 先确认键的唯一性和表的粒度，防止 many-to-many 合并导致金额膨胀。
- `concat()`、`groupby()`、`agg()`、`transform()`、`pivot_table()`、`melt()`。
- `sort_values()`、`drop_duplicates()`、`rank()`。

### 时间序列和性能

- 按日、月进行 `groupby` 或 `resample`。
- `shift()`、`diff()`、滚动窗口和环比。
- 优先使用向量化操作和 `groupby`，减少逐行 `apply`。
- 需要逐行逻辑时才使用 `apply(axis=1)`，并知道它通常比向量化慢。

### 高频陷阱

- `SettingWithCopyWarning` 和链式赋值；使用 `.loc` 或 `.copy()`。
- 把订单级表和订单商品级表直接合并，导致一笔订单重复。
- `merge` 前没有检查重复键。
- 日期包含时间部分，导致看似相同的日期无法连接。
- 把缺失推广费误当作 0，或者把“没有发生”与“没有下载到”混为一谈。
- 把展示用的格式化字符串当成数值继续计算。

你当前项目最值得复习的 pandas 例子是：读取多张 Excel、统一字段、日期规范化、订单与日报对账、套餐展开、按有效期匹配成本、分组汇总到日和月、使用 `indicator` 识别 `left_only/both`。

## 9. MySQL / SQL 面试重点

### 基础查询

- `SELECT`、`WHERE`、`ORDER BY`、`LIMIT`、`DISTINCT`。
- `NULL` 的三值逻辑，`IS NULL`，`COALESCE()`、`IFNULL()`。
- `CASE WHEN`、字符串函数、数值函数、日期函数。
- `GROUP BY`、聚合函数和 `HAVING` 的区别。

### JOIN 和数据粒度

- `INNER JOIN`、`LEFT JOIN`、自连接。
- 连接条件写错会造成行数和金额成倍增加。
- 面试时先说清楚每张表的一行代表什么，再写 JOIN。
- 熟悉“保留左表全部记录但补充右表信息”的 `LEFT JOIN`。

### CTE、子查询和窗口函数

- `WITH` CTE 用于拆分复杂逻辑。
- 子查询用于先聚合、再连接或筛选。
- `ROW_NUMBER()`：每个订单保留最新一条记录。
- `RANK()` / `DENSE_RANK()`：排名。
- `LAG()` / `LEAD()`：比较前后日期或前后订单。
- `SUM() OVER(PARTITION BY ... ORDER BY ...)`：累计收入、分组累计。

### MySQL 实务

- `DATE_FORMAT()`、`DATE()`、`STR_TO_DATE()`。
- `DECIMAL` 适合金额，避免用浮点保存财务金额。
- 主键、唯一键、外键、索引和 `EXPLAIN`。
- 事务、提交、回滚和批量更新的基本概念。
- `INSERT`、`UPDATE`、`DELETE` 的安全条件；更新和删除前先用 `SELECT` 验证筛选范围。

### 建议重点练习的题型

1. 从订单商品表汇总到订单级，避免重复计算订单金额。
2. 按有效期找出下单当天生效的最新成本记录。
3. 按平台和日期汇总收入、成本、推广费和贡献余额。
4. 找出日报和订单表数量不一致的日期。
5. 排除取消订单，保留实际发生的平台费用。
6. 计算每个平台的订单数、客单价、订单贡献和环比变化。

目前项目主要是 Python/pandas/Excel/Streamlit 项目，不应把 SQL 或 Power BI 写成这个项目已经使用过的技术。可以把 SQL 和 Power BI 作为第二个作品集项目，或者补充一个合成数据版本。

## 10. Power BI 项目如何包装

你的“搜索广告投放效能与转化漏斗分析”非常适合作为第二个作品集项目，建议包装成：

**Search Advertising Effectiveness & Conversion Funnel Analysis**

### 业务问题

- 哪些渠道、广告组或关键词带来高质量转化？
- 曝光 → 点击 → 到站 → 注册/咨询 → 成交，最大的流失环节在哪里？
- 预算增加后，CPA、ROAS 或转化率是否改善？

### 数据模型

建议采用星型模型：

- 事实表：日期、平台、广告系列、曝光、点击、花费、到站、线索、成交、收入。
- 维度表：日期、平台、广告系列、产品、地区或设备。

### 必须能解释的指标

- CTR = 点击 / 曝光。
- CPC = 花费 / 点击。
- CVR = 转化 / 点击或转化 / 到站，必须说明分母。
- CPA/CAC = 花费 / 转化客户。
- ROAS = 广告带来的收入 / 广告花费。
- 每个漏斗阶段的转化率和流失率。

### 作品集应展示

- Power Query 做了什么清洗。
- 为什么选择星型模型。
- DAX 度量值，而不是只展示静态计算列。
- 仪表板页面：总览、渠道对比、漏斗、趋势、明细下钻。
- 一个真实的业务结论和一个建议动作。
- 数据范围、归因口径、缺失数据和限制。

如果原始广告数据不能公开，不要直接上传 `.pbix` 或截图中的敏感金额。可以公开脱敏截图、PDF 页面和合成数据说明，并在面试时演示本地版本。

## 11. LinkedIn 和远程岗位行动建议

### 个人定位

你的定位可以是：

> Data Analyst focused on operations, marketing performance, and decision-ready dashboards | Python, pandas, SQL, Power BI, Streamlit

但技术栈必须与能展示的作品一致。当前店铺项目可以明确写 Python、pandas、Excel/CSV、Streamlit；SQL 和 Power BI 用你能够在面试中讲清楚的第二个项目来支撑。

### LinkedIn 页面

- Headline 不要只写“正在找工作”，要写分析方向、业务场景和工具。
- About 采用“我解决什么问题 → 我用什么方法 → 我能带来什么结果”的结构。
- Featured 区放 GitHub、店铺经营案例、Power BI 截图/PDF 和一篇短分析文章。
- Skills 只放能举例说明的技能。
- 开启 Open to Work 时填写目标职位、远程地点类型、雇佣形式和目标地区。
- 为 Data Analyst、Operations Analyst、Marketing Analyst、Reporting Analyst、BI Analyst 等关键词分别建立提醒。

LinkedIn 官方说明中，职位推荐会参考你的职位、地点和工作类型偏好；Featured 区可以展示文章、链接、文档和外部作品。因此要把作品集放到 Featured，而不是只放在个人简介里。

### 远程岗位的现实限制

“Remote”不一定等于全球可雇佣。很多欧美岗位仍然限制国家、时区、雇佣主体、税务或工作许可。投递前检查 `Remote - country/region`、工作时间重叠要求、是否接受 contractor、是否需要当地工作授权。

### 每份申请怎么准备

为每个岗位维护一个小表：岗位名称、国家/时区、关键技能、匹配作品、简历关键词、投递日期、联系人、面试状态。简历和 About 只针对岗位做小幅调整，不要每次完全重写。

面试中优先讲两个项目：

1. 店铺经营分析：体现脏数据处理、业务规则、对账、成本模型、异常解释和 Streamlit 看板。
2. 搜索广告漏斗：体现营销指标、SQL/Power BI、数据模型、DAX、可视化和业务建议。

这两个项目组合起来，能覆盖 operations、marketing performance、BI reporting 和 stakeholder communication，比只展示一个静态仪表板更有说服力。

## 12. 建议的下一步

1. 先按本指南整理公开仓库，不上传真实数据。
2. 新建 `sample_data/`，生成一小份合成订单、日报和成本数据。
3. 给公开版本补 `README.md`、依赖文件和一条“一键运行”说明。
4. 把店铺项目和 Power BI 项目各准备一个 3 分钟英文讲解。
5. 补一个 SQL companion project：用 DuckDB 或 MySQL 读取合成订单数据，完成订单级、日级和平台级分析。
6. 在 LinkedIn Featured 区放两个项目，并用一篇短文讲清楚一个数据质量问题和你的解决方式。
