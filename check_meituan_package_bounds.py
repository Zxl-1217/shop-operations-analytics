"""缺选菜套餐影响范围核对，不写入正式月度余额。"""

from decimal import Decimal
from pathlib import Path
import json

import pandas as pd

from inspect_meituan_items import inspect
from shop_analytics.meituan_exclusions import exclusion_reasons


ROOT = Path(__file__).resolve().parent
# 已确认菜单、单位包装线性累计口径的每份成本快照，不代表实际成本。
BOUNDS = {
    "(单人餐)招牌猪排饭+小串+小吃+饮料": ("猪排单人套餐", "10.3955", "14.5665"),
    "(单人餐)招牌鳗鱼饭+小串+小吃+饮料": ("鳗鱼单人套餐", "12.0495", "15.3395"),
    "【热销?】招牌鳗鱼饭+小串+小吃+饮料": ("鳗鱼单人套餐", "12.0495", "15.3395"),
    "【超值自选】双人餐": ("超值双人餐", "12.6210", "20.1830"),
    "【随心配双人餐】自选主食2份+小吃自选×3": ("随心配双人餐", "13.6590", "31.3340"),
}


def build_missing_package_bounds(items: pd.DataFrame) -> pd.DataFrame:
    """将已确认区间应用于已完成且无选项的套餐条目。

    items来自inspect_meituan_items.inspect()的第一个返回值，每行一个商品条目。
    输入全部字段：日期、订单编号、订单状态、商品描述、商品名称、规格、
    选项原文、数量、单价、来源文件。日期原格式YYYYMMDD，数量为购买份数。
    使用日期、订单编号、订单状态、商品名称、选项原文、数量进行筛选/计算；
    其余字段原样保留，单价不用于反推选择。

    返回保留上述10字段，并新增：条目序号（原订单内从1开始）、月份、
    套餐类别、每份成本下限、每份成本上限、条目成本下限、条目成本上限、
    成本区间宽度、成本依据。金额为Decimal，含食材与包装。
    有选项、非目标套餐、已取消订单不纳入；不计算整个订单总成本或余额。
    本函数仅适用于已由读取器核验为美团33128323的订单，不接受混合门店。
    """
    columns = ["日期", "订单编号", "订单状态", "商品描述", "商品名称", "规格",
               "选项原文", "数量", "单价", "来源文件"]
    if set(columns) - set(items.columns):
        raise ValueError("商品条目缺少必要字段")
    data = items[columns].copy()
    if data[["订单编号", "订单状态", "商品名称", "日期", "数量"]].isna().any().any():
        raise ValueError("关键字段为空")
    data["条目序号"] = data.groupby("订单编号", sort=False).cumcount() + 1
    mask = (data["订单状态"].eq("已完成") & exclusion_reasons(data).eq("") & data["商品名称"].isin(BOUNDS)
            & data["选项原文"].fillna("").str.strip().eq(""))
    result = data.loc[mask].copy()
    result["日期"] = pd.to_datetime(result["日期"], format="%Y%m%d", errors="raise")
    quantity = pd.to_numeric(result["数量"], errors="raise")
    if (quantity.le(0) | quantity.mod(1).ne(0)).any():
        raise ValueError("套餐数量必须是正整数")
    result["月份"] = result["日期"].dt.strftime("%Y-%m")
    result["套餐类别"] = result["商品名称"].map(lambda n: BOUNDS[n][0])
    for side, index in [("下限", 1), ("上限", 2)]:
        result[f"每份成本{side}"] = result["商品名称"].map(lambda n: Decimal(BOUNDS[n][index]))
        result[f"条目成本{side}"] = [p * int(q) for p, q in zip(result[f"每份成本{side}"], quantity)]
    result["成本区间宽度"] = result["条目成本上限"] - result["条目成本下限"]
    result["成本依据"] = "缺选菜明细；合法组合区间；包装按单位累计；非实际成本"
    return result


def verify_cost_snapshot():
    """当前成本变化时拒绝使用旧区间，避免把确认快照当成永久价格。"""
    snapshot = json.loads((ROOT / "outputs/meituan_bounds/costs.json").read_text(encoding="utf-8"))
    current = pd.read_excel(ROOT / "补充资料.xlsx", sheet_name="商品成本", header=3).dropna(how="all")
    if current["商品或耗材名称"].duplicated().any():
        raise ValueError("成本存在多个版本，请重新计算区间")
    lookup = current.set_index("商品或耗材名称")
    for name, old in snapshot.items():
        if name not in lookup.index:
            raise ValueError(f"成本记录变化，请重新计算区间：{name}")
        row = lookup.loc[name]
        for column, key in [("食材单位成本", "food"), ("包装耗材单位成本", "pack")]:
            value = None if pd.isna(row[column]) else float(row[column])
            previous = None if pd.isna(old[key]) or old[key] == "#N/A" else old[key]
            if value != previous:
                raise ValueError(f"成本变化，请重新计算区间：{name}/{column}")
        if str(row["成本生效日期"]) != old["start"] or not pd.isna(row["成本结束日期"]):
            raise ValueError(f"成本有效期变化，请重新计算区间：{name}")


def main():
    verify_cost_snapshot()
    items, failures, orders, files = inspect()
    if failures:
        raise ValueError("存在解析失败，不能出具完整影响统计")
    detail = build_missing_package_bounds(items)
    totals = detail.groupby("月份", as_index=False).agg(
        受影响订单数=("订单编号", "nunique"), 套餐条目数=("订单编号", "size"),
        套餐购买份数=("数量", "sum"), 套餐成本下限=("条目成本下限", "sum"),
        套餐成本上限=("条目成本上限", "sum"), 区间宽度=("成本区间宽度", "sum"))
    completed = orders.loc[orders["订单状态"].eq("已完成")].copy()
    completed["月份"] = pd.to_datetime(completed["日期"], format="%Y%m%d").dt.strftime("%Y-%m")
    counts = completed.groupby("月份")["订单编号"].nunique()
    totals["已下载完成订单数"] = totals["月份"].map(counts)
    totals["受影响订单占比"] = totals["受影响订单数"] / totals["已下载完成订单数"]
    affected = orders.loc[orders["订单编号"].isin(detail["订单编号"])]
    refund_flags = affected[["是否部分退款", "是否全额退款"]].value_counts(dropna=False)
    print("\n缺选菜套餐月度影响（非整单成本、非余额）：")
    print(totals.to_string(index=False))
    print("\n受影响订单退款标记：")
    print(refund_flags.to_string())
    dates = pd.to_datetime(orders["日期"], format="%Y%m%d")
    lines = ["# 美团缺选菜套餐影响核对", "",
             "只统计已完成订单中的目标套餐。所有金额为该套餐条目的食材和包装区间，不是整笔订单成本、利润或实际成本。",
             f"订单数据范围：{dates.min():%Y-%m-%d}至{dates.max():%Y-%m-%d}；不代表末月整月。不取区间中点，不回写正式计算。",
             "本表仅覆盖已确认区间的套餐类型；其他新出现的缺选菜套餐须查看商品规则例外清单，不自动套用已有区间。",
             "区间来源：outputs/meituan_bounds/美团套餐成本区间确认.xlsx；包装按2026-09-24最终确认的不合装口径。",
             "同订单其他商品未计入此区间；已完成订单的退款标记仅披露，本步不据退款金额推算实际出餐或损耗。", "",
             "## 月度影响", "", "|" + "|".join(totals.columns) + "|", "|" + "|".join(["---"]*len(totals.columns)) + "|"]
    for row in totals.itertuples(index=False, name=None):
        lines.append("|" + "|".join(str(v) if i != len(row)-1 else f"{v:.2%}" for i,v in enumerate(row)) + "|")
    lines += ["", "## 退款标记", "", "```text", refund_flags.to_string(), "```", "", "## 套餐条目明细", "",
              "|日期|订单编号|条目序号|套餐原名|数量|成本下限|成本上限|来源文件|", "|---|---|---|---|---:|---:|---:|---|"]
    for _, row in detail.sort_values(["日期", "订单编号", "条目序号"]).iterrows():
        lines.append("|" + "|".join(str(row[c]) for c in ["日期","订单编号","条目序号","商品名称","数量","条目成本下限","条目成本上限","来源文件"]) + "|")
    path = ROOT / "学习输出/美团缺选菜套餐影响核对.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print("\n输出：", path)


if __name__ == "__main__":
    main()
