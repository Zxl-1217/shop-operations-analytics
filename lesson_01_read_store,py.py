from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

# 设置中文字体，避免绘图时中文显示成方框
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei","SimHei"]
plt.rcParams["axes.unicode_minus"] = False
# 第一步：读取7月门店日表，并核对有效订单总数

# 使用脚本所在目录定位项目，不依赖PyCharm 的运行目录
PROJECT_DIR = Path(__file__).resolve().parent
REPORT_DIR = PROJECT_DIR / "源数据报表" / "2026-07" / "门店报表"
# 查找日表，避免把月表或汇总表重复算进去
file = list(REPORT_DIR.glob("*按天.xlsx"))

if len(file) != 1:
    raise ValueError(f"预期找到1份门店日表，实际找到{len(file)}份")

report_path = file[0]

# 门店编号是标识，不应作为数字参与计算
daily = pd.read_excel(
    report_path,
    sheet_name="data",
    dtype={"门店编号": "string"},
)

required_columns = ["日期","门店编号","有效订单","收入"]
missing_columns = set(required_columns) - set(daily.columns)

if missing_columns:
    raise ValueError(f"报表缺少字段：{sorted(missing_columns)}")

daily["日期"] = pd.to_datetime(daily["日期"], errors="raise")

for column in ["有效订单","收入"]:
    daily[column] = pd.to_numeric(daily[column], errors="raise")

# 缺失数据不能悄悄跳过后求和
if daily[required_columns].isna().any().any():
    raise ValueError("关键字段存在空值，请检查源报表")

# 每个门店每天只能有一条日汇总记录
if daily.duplicated(["门店编号","日期"]).any():
    raise ValueError("存在重复的门店日期，请检查源报表")

# print("读取文件：", report_path.name)
# print("数据行数：",len(daily))
# print("日期范围：",daily["日期"].min(),"至",daily["日期"].max())
# print(daily[required_columns].head())
#
# print("有效订单总数：", daily["有效订单"].sum())
# print(f"平台报表收入合计：{daily['收入'].sum():.2f} 元")

# 第二步： 核对平台收入，并计算单均收入
for column in ["营业额","支出"]:
    daily[column] =pd.to_numeric(daily[column], errors="raise")

if daily[["营业额","支出"]].isna().any().any():
    # 这两列中，只要任何一个单元格为空，就进入这里
    raise ValueError("营业额或支出存在空值")

# 检查每一行是否满足：收入 = 营业额 - 支出
daily["收入核对差额"] = (
    daily["营业额"] - daily["支出"] - daily["收入"]
).round(2)

# 筛选出收入 != 营业额 - 支出的异常行数据
abnormal = daily.loc[
    daily["收入核对差额"].abs() > 0.01,
    ["日期", "营业额", "支出", "收入", "收入核对差额"]
]

if not abnormal.empty:
    print("以下日期收入未对平：")
    print(abnormal.to_string(index=False))
else:
    print("收入核对通过：每日营业额减支出与收入一致")

# 零订单日的单均收入没有意义，保留为缺失值
daily["单均收入"] = daily["收入"].div(
    daily["有效订单"].where(daily["有效订单"] > 0)
)

# 整月单均收入： 总收入除以总有效订单
total_orders = daily["有效订单"].sum()

if total_orders > 0:
    monthly_average = daily["收入"].sum() / total_orders
    print(f"7月单均收入：{monthly_average:.2f} 元/单")

print(
    daily[["日期", "有效订单", "收入","单均收入"]]
    .head(20)
    .to_string(index=False)
)

# 第三步：绘制7月份每日经营趋势图

# 折线按数据行顺序连接，画图前先按日期排序
fig, axes = plt.subplots(
    nrows=2,
    ncols=1,
    figsize=(12, 7),
    sharex=True,
    layout="constrained",
)

axes[0].plot(
    daily["日期"],
    daily["有效订单"],
    marker="o",
    markersize=4,
    color="#287D65",
)
axes[0].set_title("2026年7月每日经营趋势")
axes[0].set_ylabel("有效订单（笔）")
axes[0].set_ylim(bottom=0)

axes[1].plot(
    daily["日期"],
    daily["收入"],
    marker="o",
    markersize=4,
    color="#C27332",
)
axes[1].set_ylabel("平台报表收入（元）")
axes[1].set_xlabel("日期")
axes[1].set_ylim(bottom=0)

for ax in axes:
    ax.grid(axis="y", alpha=0.25)

# 日期标签每隔5天显示一次，避免挤在一起
axes[1].xaxis.set_major_locator(mdates.DayLocator(interval=5))
axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))

output_dir = PROJECT_DIR / "学习输出"
output_dir.mkdir(parents=True, exist_ok=True)
image_path = output_dir / "2026-07每日经营趋势.png"

# 先保存，再显示
fig.savefig(image_path, dpi=150)
print("趋势图已保存：", image_path)

plt.show()