"""京东报表只读初检，不推断订单状态，不计算或发布成本。"""

from pathlib import Path
import re
from decimal import Decimal

import pandas as pd

ROOT = Path(__file__).resolve().parent


def load_reports(kind):
    """kind为报表目录名称，如订单报表、门店报表；返回原字段及来源文件。

    每个文件读取数据工作表。订单编号按字符串读取并去除首尾空白，保留长编号精度。
    不删除无完成时间订单，不将缺失金额填零。完整原字段写入本次初检报告。
    """
    files = sorted((ROOT / "源数据报表").glob(f"*/{kind}/京东外卖/*.xlsx"))
    files = [path for path in files if not path.name.startswith("~$")]
    if not files:
        raise ValueError(f"缺少{kind}")
    frames = []
    for path in files:
        frame = pd.read_excel(path, sheet_name="数据", dtype={"订单编号": str, "门店id": str})
        if set(frame["门店id"].dropna()) != {"23429767"} or frame["门店id"].isna().any():
            raise ValueError(f"门店编码异常：{path}")
        if "订单编号" in frame:
            frame["订单编号"] = frame["订单编号"].str.strip()
        frame["来源文件"] = str(path.relative_to(ROOT))
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def parse_items(text):
    """text为单笔订单商品信息字符串，格式为描述,单价,数量，以/分隔。

    返回字典列表，每项字段：商品描述(str)、单价(Decimal)、数量(int)。
    不推断标准商品名或套餐选项，无法完整解析时抛出ValueError。
    """
    records = []
    for part in str(text).split("/"):
        match = re.fullmatch(r"(.+),([0-9]+(?:\.[0-9]+)?),([1-9][0-9]*)", part.strip())
        if not match:
            raise ValueError(f"商品信息无法解析：{part}")
        records.append({"商品描述": match[1], "单价": Decimal(match[2]), "数量": int(match[3])})
    return records


def table(frame):
    def fmt(value):
        return "缺失" if pd.isna(value) else str(value).replace("|", "\\|").replace("\n", " ")
    return "\n".join(["|" + "|".join(frame.columns) + "|", "|" + "|".join(["---"] * len(frame.columns)) + "|"] + ["|" + "|".join(fmt(v) for v in row) + "|" for row in frame.itertuples(index=False, name=None)])


def main():
    orders, daily = load_reports("订单报表"), load_reports("门店报表")
    if orders["订单编号"].isna().any() or orders["订单编号"].duplicated().any() or daily["日期"].duplicated().any():
        raise ValueError("订单编号缺失/重复或日报日期重复")
    items = []
    for _, row in orders.iterrows():
        for number, item in enumerate(parse_items(row["商品信息"]), 1):
            items.append({"日期": row["日期"], "订单编号": row["订单编号"], "条目序号": number, **item})
    items = pd.DataFrame(items)
    missing = orders.loc[orders["完成时间"].isna()]
    counts = daily[["日期", "有效订单"]].merge(orders.groupby("日期").size().rename("下载订单条数"), on="日期", how="outer", validate="one_to_one")
    counts["下载订单条数"] = counts["下载订单条数"].fillna(0)
    counts["条数差额"] = counts["下载订单条数"] - counts["有效订单"]
    descriptions = items.groupby("商品描述").agg(条目数=("订单编号", "size"), 购买数量=("数量", "sum")).reset_index()
    packages = items.loc[items["商品描述"].str.contains("自选|套餐|小串|双人餐", regex=True)]
    income_bad = daily.loc[(daily["营业额"] - daily["支出"] - daily["收入"]).abs().gt(0.011) | daily[["营业额", "支出", "收入"]].isna().any(axis=1)]
    lines = ["# 京东报表接入初检", "", f"门店23429767；日报{len(daily)}天，订单{len(orders)}笔，商品条目{len(items)}条。", "",
             "此报告不认定空完成时间等于取消，也不假定跨平台同名套餐选项和包装相同。未更新网页或计算经营余额。", "",
             f"营业额减支出等于收入：异常{len(income_bad)}天。缺少完成时间：{len(missing)}笔。", "",
             "## 请确认", "",
             "1. 下列无完成时间订单是否均已取消且未出餐？是否商责取消不能代表全部取消状态。",
             "2. 下列自选商品是否可以取得选择明细？如不能，请确认各套餐完整可选范围、必选数量及包装规则。",
             "3. 京东日报收入是否尚未扣门店推广消耗？有无从主账户充值且已计入支出的情况？", "",
             "## 无完成时间订单", "", table(missing[["日期", "订单编号", "商品信息", "顾客实付", "是否商责取消", "商责取消原因"]]), "",
             "## 订单条数差额", "", table(counts.loc[counts["条数差额"].ne(0)]), "",
             "## 自选与套餐原始条目", "", table(packages), "",
             "## 全部商品描述及出现次数", "", table(descriptions), "",
             "## 输入字段说明", "", "订单报表：每行一笔订单，原字段及新增来源文件如下：", "、".join(orders.columns), "",
             "门店日报：每行一个门店日期，原字段及新增来源文件如下：", "、".join(daily.columns), "",
             "解析条目：每行一个订单商品条目，字段如下：", "、".join(items.columns)]
    path = ROOT / "学习输出/京东报表接入初检.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"DAYS {len(daily)} ORDERS {len(orders)} ITEMS {len(items)} MISSING_FINISH {len(missing)} PACKAGE_ITEMS {len(packages)} INCOME_ISSUES {len(income_bad)}")
    print(descriptions.loc[descriptions["商品描述"].str.contains("自选|小串|双人餐")].to_string(index=False))
    print(path)


if __name__ == "__main__":
    main()
