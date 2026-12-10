# Streamlit Community Cloud 部署说明

本文记录“店铺经营看板”部署到 Streamlit Community Cloud 的完整流程，方便以后重新部署、更新数据或排查问题。

## 1. 项目基本信息

- GitHub 仓库：`https://github.com/Zxl-1217/shop-operations-analytics`
- 默认分支：`main`
- Streamlit Cloud 公网地址：<https://shop-operations-analytics-hr6xgsuwbbtfpjhooxn8ud.streamlit.app/>
- Streamlit 入口文件：`app.py`
- OSS Bucket：`shop-operations-analytics`
- OSS 数据前缀：`data/`
- 依赖文件：`requirements.txt`

公网地址可以直接分享给面试官或其他访问者。由于看板本身没有登录限制，任何拿到链接的人都可以看到看板展示的数据和指标；但 OSS 中的源文件仍然应该保持私有。

## 2. 整体部署架构

项目没有把真实源数据提交到 GitHub，而是采用下面的结构：

```text
访问者浏览器
        │
        ▼
Streamlit Community Cloud
        │ 读取 App settings → Secrets 中的 OSS 凭证
        ▼
阿里云 OSS（私有 Bucket）
        │ 下载 data/ 前缀下的报表
        ▼
Streamlit 临时运行目录
        │
        ▼
app.py 读取数据并展示各平台看板
```

这样做的好处是：

1. GitHub 中只保存代码、文档和示例配置，不保存真实报表和 AccessKey。
2. OSS Bucket 可以保持私有，不需要公开文件链接，也不需要配置 CORS。
3. 看板启动时由服务端从 OSS 下载文件，现有 pandas 和 Excel 读取逻辑不需要全部改写。
4. 访问者只看到 Streamlit 页面，不会直接拿到 OSS 的 AccessKey。

## 3. 第一步：准备 GitHub 项目

Streamlit Cloud 会从 GitHub 拉取代码，因此需要先确认代码已经推送到远程仓库。

在项目根目录执行：

```bash
git status
git add -A
git commit -m "Update Streamlit deployment"
git push origin main
```

如果没有新的修改，`git status` 应该显示：

```text
nothing to commit, working tree clean
```

如果推送时提示远程有本地没有的提交，可以先同步：

```bash
git pull --rebase origin main
git push origin main
```

如果只是 `Failed to connect to github.com:443` 或 `Connection was reset`，属于网络、代理或防火墙问题，不是代码提交问题。网络恢复后重新执行 `git push origin main` 即可。

## 4. 第二步：在阿里云 OSS 中保存数据

### 4.1 创建或使用 Bucket

本项目使用的 Bucket 是：

```text
shop-operations-analytics
```

Bucket 可以使用默认私有读写权限。不要为了让 Streamlit Cloud 读取文件而把整个 Bucket 设置成公共读，因为看板代码会通过服务端凭证读取 OSS，不需要公开对象 URL。

### 4.2 OSS 目录结构

当前 OSS 中的对象结构应保持如下形式：

```text
data/
├─ 源数据报表/
├─ 补充资料/
├─ 补充资料.xlsx
├─ 补充资料_成本日期更新版.xlsx
├─ 美团外卖推广充值记录.xlsx
├─ 学习输出/
│  └─ 美团商品名称确认结果.xlsx
└─ outputs/
   └─ meituan_bounds/
      └─ costs.json
```

这里的 `data/` 是 OSS 对象前缀，不一定是真实的文件系统目录。代码配置中应填写：

```toml
prefix = "data/"
```

不要填写成 `data`、`/data/` 或 OSS 控制台页面的完整 URL。

### 4.3 当前代码会同步哪些对象

`shop_analytics/oss_data.py` 会遍历 `data/` 前缀下的对象，并且只同步以下内容：

- `源数据报表/` 下的报表文件；
- `补充资料/` 下的文件；
- `学习输出/` 下的文件；
- `outputs/` 下的结果或规则文件；
- 根目录下的 `补充资料.xlsx`；
- 根目录下的 `补充资料_成本日期更新版.xlsx`；
- 根目录下的 `美团外卖推广充值记录.xlsx`。

允许的文件后缀包括：`.csv`、`.xlsx`、`.xls`、`.json` 和 `.ndjson`。

当前启动时至少需要这些文件：

```text
补充资料.xlsx
美团外卖推广充值记录.xlsx
学习输出/美团商品名称确认结果.xlsx
outputs/meituan_bounds/costs.json
源数据报表/（至少包含报表文件）
```

### 4.4 目录占位对象

OSS 控制台有时会生成类似下面的零字节目录占位对象：

```text
data/
```

代码会跳过以 `/` 结尾的对象，不会把它当成真实数据文件。真正需要上传的是目录下的报表对象，例如：

```text
data/源数据报表/2026-09/门店报表/xxx.xlsx
```

## 5. 第三步：创建 RAM 用户和 AccessKey

为了让 Streamlit Cloud 读取 OSS，创建了一个专用 RAM 用户，而不是使用阿里云主账号。

### 5.1 创建 RAM 用户

在阿里云控制台进入 RAM 访问控制，创建专用用户，例如：

```text
shop-operations-analytics-reader
```

创建 AccessKey 时会得到：

- `AccessKey ID`
- `AccessKey Secret`

`AccessKey Secret` 通常只在创建时完整显示一次，需要立即保存到安全位置。

### 5.2 授予只读权限

该 RAM 用户只需要读取指定 OSS Bucket 的权限。推荐使用“最小权限”原则，只授予：

- 查看 Bucket 或列出指定前缀对象的权限；
- 读取对象内容的权限；
- 不授予删除、覆盖、上传或修改 Bucket 配置的权限。

实际权限名称可能会随着阿里云控制台版本变化，但核心要求是：

```text
只读 OSS 对象
```

如果权限过宽，AccessKey 泄露后的风险会增大；如果权限过窄，页面可能出现“列出 OSS 数据对象失败”或“下载 OSS 数据失败”。

### 5.3 AccessKey 的保存位置

本机敏感配置文件保存为：

```text
D:\MyProject\Codex_project_shop_model\streamlit\secrets.toml
```

这个文件只用于本地保存真实凭证，不能提交到 GitHub。项目的 `.gitignore` 已经忽略敏感配置和本地数据文件。公开仓库中只保留：

```text
streamlit_secrets.example.toml
```

该示例文件只能放占位符，不能放真实的 `AccessKey ID` 或 `AccessKey Secret`。

如果 AccessKey 曾经被误提交到 GitHub，应立即在阿里云 RAM 中禁用或删除旧 AccessKey，重新生成新的凭证。仅仅删除 GitHub 当前页面上的文件并不能消除历史提交中的泄露风险。

> 说明：Streamlit Cloud 不会读取本机的 `secrets.toml` 文件，而是读取应用设置中的 Secrets。也就是说，本机文件用于本地运行，云端需要另外配置一份相同结构的 Secrets。

## 6. 第四步：代码如何读取 OSS 数据

### 6.1 `app.py` 的启动流程

Streamlit 启动 `app.py` 后，大致按以下顺序执行：

1. 导入 Streamlit、pandas 和项目分析模块；
2. 读取 `st.secrets["oss"]`；
3. 调用 `sync_oss_data()`；
4. 使用 OSS 配置创建只读 Bucket 连接；
5. 遍历 `data/` 前缀下的对象；
6. 跳过目录占位对象、临时文件和不在同步范围内的文件；
7. 将对象下载到 Streamlit 当前容器的临时项目目录；
8. 检查必要文件是否齐全；
9. 在 OSS 模式下自动生成淘宝闪购结果快照；
10. 根据侧边栏选择展示淘宝闪购、美团外卖、京东外卖或同店汇总。

### 6.2 `shop_analytics/oss_data.py` 的作用

这个模块负责：

- 读取 OSS Secrets；
- 创建 `oss2.Auth` 或 STS 认证；
- 连接指定 Bucket；
- 按 `prefix = "data/"` 列出对象；
- 防止 `../` 等路径穿越写入项目目录之外；
- 下载报表并保持原有目录结构；
- 检查看板所需文件是否存在；
- 写入 `.oss_data_manifest.json` 记录数据版本和已下载对象。

分析模块仍然按照本地路径读取文件，因此不需要把每个 Excel 读取函数都改成直接读取 OSS 流。

### 6.3 `data_version` 的作用

为了避免用户每次切换平台或月份时都重新下载全部文件，程序会记录一个数据版本。示例：

```toml
data_version = "2026-12-10-v1"
```

如果 OSS 数据发生变化，仅仅覆盖 OSS 文件还不一定会触发重新下载。上传新数据后，需要把 `data_version` 改成新的值，例如：

```toml
data_version = "2026-12-10-v2"
```

然后在 Streamlit Cloud 重启或重新部署应用。版本值不要求固定格式，但每次数据更新必须变化。

## 7. 第五步：准备 `requirements.txt`

Streamlit Cloud 会在部署时读取项目根目录的 `requirements.txt`，并自动安装依赖。当前依赖包括：

```text
pandas==3.0.5
numpy==2.5.3
openpyxl==3.1.5
streamlit==1.63.0
oss2>=2.18.0
```

其中：

- `pandas`：读取、清洗和汇总表格数据；
- `numpy`：数值计算；
- `openpyxl`：读取 Excel 文件；
- `streamlit`：运行网页看板；
- `oss2`：连接阿里云 OSS 并下载数据。

只要修改了依赖文件，就需要提交并推送：

```bash
git add requirements.txt
git commit -m "Update Python dependencies"
git push origin main
```

## 8. 第六步：在 Streamlit Community Cloud 创建应用

### 8.1 创建应用

1. 登录 Streamlit Community Cloud。
2. 选择创建新应用。
3. 连接 GitHub 账号。
4. 选择仓库：

   ```text
   Zxl-1217/shop-operations-analytics
   ```

5. 选择分支：

   ```text
   main
   ```

6. 设置主文件：

   ```text
   app.py
   ```

7. 点击 Deploy。

### 8.2 配置 Secrets

应用创建后，进入应用管理页面，选择：

```text
Manage app → Settings → Secrets
```

填写 TOML 配置。格式如下，真实凭证位置使用实际值替换：

```toml
[oss]
endpoint = "https://oss-cn-hangzhou.aliyuncs.com"
region = "cn-hangzhou"
bucket = "shop-operations-analytics"
access_key_id = "你的只读AccessKey ID"
access_key_secret = "你的只读AccessKey Secret"
prefix = "data/"
data_version = "2026-12-10-v1"
```

如果 Bucket 实际所在地域不是杭州，应以 OSS 控制台显示的地域和 Endpoint 为准。

配置时注意：

- `[oss]` 必须保留；
- `bucket` 必须写 Bucket 名称，不是 OSS 公网 URL；
- `prefix` 必须是 `data/`；
- AccessKey 前后不要多复制空格或引号；
- Secrets 只配置在 Streamlit Cloud，不要写进 `app.py`；
- 不要把 Secrets 截图上传到 GitHub 或作品集。

保存 Secrets 后，点击重启或重新部署，使新配置生效。

## 9. 第七步：部署完成后的检查

部署完成后，打开公网地址：

<https://shop-operations-analytics-hr6xgsuwbbtfpjhooxn8ud.streamlit.app/>

按照下面顺序检查：

1. 页面是否能显示“店铺经营看板”；
2. 侧边栏是否能看到“淘宝闪购”；
3. 淘宝闪购是否能选择门店和月份；
4. 是否能看到有效订单、平台报表收入、单均收入和经营余额；
5. 切换到“美团外卖”；
6. 切换到“京东外卖”；
7. 切换到“同店汇总”；
8. 分别选择不同月份，确认数据能正常加载；
9. 打开每日明细、流量转化、新老客转化和推广费用区域。

如果页面只显示红色错误提示，进入 Streamlit Cloud 的：

```text
Manage app → Logs
```

查看完整 Python Traceback。浏览器页面为了防止数据泄露，通常只显示经过隐藏处理的错误信息。

## 10. 以后更新 OSS 数据的流程

例如新增了某个月的订单报表，建议按照下面流程操作：

1. 在本地整理并检查新报表的文件名、目录和字段；
2. 将文件上传到 OSS 的 `data/` 前缀下；
3. 保持 OSS 中的原始目录结构不变；
4. 检查必要文件没有被误删或改名；
5. 在 Streamlit Cloud 的 Secrets 中修改 `data_version`；
6. 保存 Secrets；
7. 重启或重新部署 Streamlit 应用；
8. 打开公网地址，切换到对应平台和月份检查；
9. 查看 Streamlit Logs，确认没有下载或字段错误。

例如：

```toml
data_version = "2026-12-10-v1"
```

更新数据后改为：

```toml
data_version = "2026-12-10-v2"
```

如果只修改了 GitHub 中的代码，则正常执行 `git push origin main`，Streamlit Cloud 通常会自动重新部署。若代码修改涉及数据读取逻辑，也建议同时更新 `data_version` 并重启应用。

## 11. 以后更新代码的流程

本地修改代码后，建议先进行语法检查：

```bash
python -m py_compile app.py shop_analytics/oss_data.py
```

本地启动看板：

```bash
python -m streamlit run app.py
```

确认页面可以正常运行后，再提交代码：

```bash
git status
git add -A
git commit -m "Describe the change"
git push origin main
```

Streamlit Cloud 会检测 GitHub 的 `main` 分支更新，并重新安装依赖、重新运行 `app.py`。

## 12. 常见错误和处理方法

| 错误现象 | 常见原因 | 处理方法 |
|---|---|---|
| `ModuleNotFoundError: No module named 'oss2'` | `oss2` 没有写入 `requirements.txt`，或云端还没有重新部署 | 检查 `requirements.txt`，确认有 `oss2>=2.18.0`，然后推送并重新部署 |
| `OSS Secrets 缺少字段` | Secrets 字段名拼写错误或缺少必填字段 | 对照 `[oss]` 配置模板逐项检查 |
| `OSS 前缀 data/ 下没有找到可下载的数据文件` | `prefix` 错误、Bucket 错误或 RAM 用户无列出权限 | 检查 Bucket 名称、`prefix = "data/"`、RAM 只读权限和 OSS 目录结构 |
| `OSS 对象路径不安全：data/` | 代码把 OSS 目录占位对象当成数据文件 | 使用已包含目录占位对象跳过逻辑的版本，并重新推送部署 |
| `OSS 数据已下载，但缺少必要文件` | OSS 中文件缺失、路径层级错误或名称不一致 | 对照必需文件清单和 OSS 目录结构检查 |
| 页面数据仍是旧数据 | `data_version` 没有变化，或应用没有重启 | 修改 `data_version`，保存 Secrets 后重启应用 |
| 页面提示 `ModuleNotFoundError` | 某个模块仍有错误导入名，或依赖未安装 | 查看完整 Logs，检查对应文件和 `requirements.txt` |
| GitHub 推送被拒绝 | 远程仓库存在本地没有的提交 | 执行 `git pull --rebase origin main`，解决冲突后再推送 |
| `Failed to connect to github.com:443` | 网络、代理或防火墙问题 | 检查网络和代理，恢复连接后重新执行 `git push origin main` |

## 13. 安全检查清单

每次公开分享前检查：

- [ ] GitHub 中没有真实 `secrets.toml`；
- [ ] GitHub 中没有真实 AccessKey ID 或 AccessKey Secret；
- [ ] GitHub 中没有真实源数据报表；
- [ ] OSS Bucket 仍然是私有的；
- [ ] RAM 用户不是阿里云主账号；
- [ ] RAM 用户只拥有必要的 OSS 只读权限；
- [ ] AccessKey 没有写入前端代码、README 或截图；
- [ ] Streamlit Cloud Secrets 配置正确；
- [ ] 公网页面可以正常切换四个看板；
- [ ] 不在作品集中展示订单号、客户信息或完整原始账单。

## 14. 最简记忆版

以后如果忘记部署步骤，只需要记住：

```text
1. 数据放到 OSS：shop-operations-analytics/data/
2. RAM 用户只读权限
3. GitHub 只放代码，不放真实数据和凭证
4. Streamlit Cloud 选择 main + app.py
5. App settings → Secrets 填写 [oss]
6. prefix = "data/"
7. 数据更新后修改 data_version 并重启
8. 代码更新后 git push origin main
```

