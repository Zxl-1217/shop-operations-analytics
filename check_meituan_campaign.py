"""7月神抢手订单证据及活动前后对比，不将观察差异当作因果效果。"""

import re
from decimal import Decimal
import pandas as pd

from inspect_meituan_items import inspect
from check_meituan_order_costs import assign_business_dates
from check_same_store_balance import calculation_signature
from shop_analytics.config import PROJECT_DIR, SOURCE_DIR
from shop_analytics.jd import decimal_amount
from inspect_jd_reports import table

FLAGS = ["神抢手用券核销订单", "神抢手一口价商品订单"]
TARGETS = {
    "【单人餐】超级自选双拼": ("超级自选双拼", "34.0", "14.1"),
    "【店家主推?】超级自选双拼": ("超级自选双拼", "34.0", "14.1"),
    "(单人餐)招牌鳗鱼饭+小串+小吃+饮料": ("鳗鱼套餐", "42.0", "16.2"),
    "【热销?】招牌鳗鱼饭+小串+小吃+饮料": ("鳗鱼套餐", "42.0", "16.2"),
    "(单人餐)招牌猪排饭+小串+小吃+饮料": ("猪排套餐", "40.0", "16.1"),
    "【随心配双人餐】自选主食2份+小吃自选×3": ("双人餐", "57.0", "20.1"),
}
PLATFORM_SUBSIDY = {"超级自选双拼": "2", "鳗鱼套餐": "5", "猪排套餐": "4", "双人餐": "7"}


def find_activity(text, name):
    """text为整单活动信息字符串；name为一个商品基础名称字符串。
    返回匹配该名称的活动记录列表，每项为字典，全部字段：原价、现价、商家承担、平台承担、用户承担、原文。
    金额为Decimal，承担字段缺失时为None；活动现价可能为券后0元，不能当顾客实付。
    只提取原文明示值，不把一条活动金额乘数量，不用统一规则替换原文。
    """
    if not isinstance(text, str):
        return []
    pattern = r"购买" + re.escape(name) + r"原价(\d+(?:\.\d+)?)元现价(\d+(?:\.\d+)?)元\[([^\]]+)\]"
    records = []
    for match in re.finditer(pattern, text):
        merchant = re.search(r"商家承担:\s*(\d+(?:\.\d+)?)元", match[3])
        records.append({"原价": Decimal(match[1]), "现价": Decimal(match[2]),
                        "商家承担": Decimal(merchant[1]) if merchant else None, "原文": match[0]})
        for field, label in [("平台承担", "美团承担"), ("用户承担", "用户承担")]:
            found = re.search(label + r":\s*(\d+(?:\.\d+)?)元", match[3])
            records[-1][field] = Decimal(found[1]) if found else None
    return records


def classify_price(record, name):
    """record为find_activity的一项（全部字段见其说明），name为TARGETS中的商品名称。
    返回(价格说明, 规则差异)两个字符串。原价增加、折扣额不变且价格恒等式成立时，
    标记符合用户确认的加价说明。鳗鱼加价款按原文商家承担核对恒等式，
    不强套基础款16.2元，也不认定其优惠机制已核实；不推断选项或补入套餐成本。
    用券现价为0且存在用户承担时，将二者相加作此条活动的价格核验，不当整单实付。
    """
    category, price, burden = TARGETS[name]
    base, merchant, platform = Decimal(price), Decimal(burden), Decimal(PLATFORM_SUBSIDY[category])
    actual = record["现价"] + (record["用户承担"] or Decimal(0))
    if category == "鳗鱼套餐" and record["原价"] > base:
        merchant = record["商家承担"]
        if merchant is None or merchant < 0:
            return "待核实", "鳗鱼加价款商家承担缺失或无效"
    valid = (record["商家承担"] == merchant and record["平台承担"] == platform
             and record["原价"] - actual == merchant + platform)
    if valid and record["原价"] >= base:
        extra = record["原价"] - base
        if category == "鳗鱼套餐" and extra:
            return f"符合加价说明：原价增加{extra}元；原文商家承担{merchant}元，金额对平，优惠机制未推断", ""
        return (f"符合加价选项说明：加价{extra}元" if extra else "符合基础价格规则"), ""
    return "待核实", f"原文原价{record['原价']}、商家承担{record['商家承担']}；基础规则{price}、{burden}，需核对补贴及价格关系"


def main():
    """无参数；输出7月订单分组、商品关联证据和费率差异，返回(分组表, 条目证据表)。
    读取inspect原始订单及条目，使用全部已完成订单对比金额（含成本排除订单），
    不与成本订单分母混用。订单金额字段：包装费、商家活动支出；两者均为整单字段。
    输出分组表字段：期间、订单组、订单数、包装费、商家活动支出、每单包装费、每单活动支出。
    条目表字段：订单编号、经营归属日期、商品名称、数量、订单活动标记、证据等级、活动原文、价格说明、规则差异。
    7月21日加入时刻未知，使用日期分段但不凭日期认定活动；具体条目需名称及活动原文支持。
    """
    signature = calculation_signature()
    items, failures, raw, _ = inspect()
    if failures:
        raise ValueError("条目解析失败")
    assigned = assign_business_dates(raw[["门店id", "订单编号", "日期", "订单状态", "是否预订单", "完成时间"]])
    orders = raw.merge(assigned[["订单编号", "经营归属日期"]], on="订单编号", validate="one_to_one")
    orders = orders.loc[orders["订单状态"].eq("已完成") & orders["经营归属日期"].between("2026-07-01", "2026-07-31")].copy()
    if not orders[FLAGS].isin(["是", "否"]).all().all():
        raise ValueError("活动标记缺失或未知")
    for field in ["包装费", "商家活动支出"]:
        orders[field] = orders[field].map(decimal_amount)
        if orders[field].isna().any():
            raise ValueError("整单金额缺失")
    orders["期间"] = orders["经营归属日期"].map(lambda d: "7月1-20日（20天）" if d.day < 21 else "7月21-31日（11天）")
    orders["订单组"] = orders.apply(lambda r: "一口价及用券" if r[FLAGS].eq("是").all() else
                                  "一口价" if r[FLAGS[1]] == "是" else "用券核销" if r[FLAGS[0]] == "是" else "无活动标记", axis=1)
    if orders.loc[orders["经营归属日期"].lt("2026-07-21"), FLAGS].eq("是").any().any():
        raise ValueError("活动日期前存在标记，需核验")
    summaries = []
    for period, group in orders.groupby("期间"):
        groups = [("全部已完成订单", group), *list(group.groupby("订单组"))]
        for label, part in groups:
            n = len(part)
            pack, activity = sum(part["包装费"], Decimal(0)), sum(part["商家活动支出"], Decimal(0))
            summaries.append({"期间": period, "订单组": label, "订单数": n, "包装费": pack,
                              "商家活动支出": activity, "每单包装费": pack/n, "每单活动支出": activity/n})
    evidence = []
    for _, item in items.loc[items["订单编号"].isin(orders["订单编号"])].iterrows():
        name = item["商品名称"]
        if name not in TARGETS and "双人餐" not in name:
            continue
        row = orders.loc[orders["订单编号"].eq(item["订单编号"])].iloc[0]
        flagged = row["订单组"] != "无活动标记"
        matches = find_activity(row["活动信息"], name)
        linked = flagged and len(matches) == 1 and name in TARGETS
        difference = ""
        price_note = "未关联，不判断价格"
        if linked:
            price_note, difference = classify_price(matches[0], name)
        evidence.append({"订单编号": item["订单编号"], "经营归属日期": row["经营归属日期"], "商品名称": name,
                         "数量": item["数量"], "订单活动标记": row["订单组"],
                         "证据等级": "标记+同名活动原文关联" if linked else "候选，未关联" if flagged else "无活动标记",
                         "活动原文": " / ".join(m["原文"] for m in matches), "价格说明": price_note, "规则差异": difference})
    details = pd.DataFrame(evidence)
    linked = details.loc[details["证据等级"].eq("标记+同名活动原文关联")]
    product_summary = linked.groupby("商品名称", as_index=False).agg(关联订单数=("订单编号", "nunique"), 关联购买单位数=("数量", "sum"))
    product_summary["每单位1元收费恢复情景"] = product_summary["关联购买单位数"]
    unresolved = orders.loc[orders["订单组"].ne("无活动标记") & ~orders["订单编号"].isin(linked["订单编号"]), ["订单编号", "商品信息", "活动信息", *FLAGS]]
    # 订单与日报独立对账，不把订单汇总默认当作日报金额。
    day_frames = []
    for path in SOURCE_DIR.glob("2026-07/门店报表/美团外卖/*按天.csv"):
        day_frames.append(pd.read_csv(path, encoding="gb18030", dtype={"门店id": "string"}))
    daily = pd.concat(day_frames, ignore_index=True)
    if not daily["门店id"].eq("33128323").all() or daily["日期"].duplicated().any():
        raise ValueError("日报门店或日期异常")
    daily["日期"] = pd.to_datetime(daily["日期"].astype(str), format="%Y%m%d")
    if set(daily["日期"]) != set(pd.date_range("2026-07-01", "2026-07-31")):
        raise ValueError("缺少完整7月日报")
    checks = []
    for date, source in daily.set_index("日期").iterrows():
        group = orders.loc[orders["经营归属日期"].eq(date)]
        diff = {"日期": date, "订单数差": len(group)-int(source["有效订单"])}
        for key in ["包装费", "商家活动支出"]:
            value = decimal_amount(source[key])
            if value is None:
                raise ValueError("日报金额缺失")
            diff[key+"差"] = sum(group[key], Decimal(0)) - value
        checks.append(diff)
    checks = pd.DataFrame(checks)
    exceptions = checks.loc[checks["订单数差"].ne(0) | checks["包装费差"].abs().gt(Decimal("0.01")) | checks["商家活动支出差"].abs().gt(Decimal("0.01"))]
    if signature != calculation_signature():
        raise ValueError("计算期间输入变化")
    summary = pd.DataFrame(summaries)
    def display(frame):
        return frame.map(lambda v: f"{v:.4f}" if isinstance(v, Decimal) else v.strftime("%Y-%m-%d") if isinstance(v, pd.Timestamp) else v)
    lines = ["# 美团7月21日前后神抢手对比", "", "源报表使用神抢手字样，用户称神枪手。仅美团33128323，所有已完成订单，含成本排除订单；不得与成本订单分母混用。",
             "用户确认：6月至7月除7月21日参加活动外，无其他满减、折扣商品、优惠券调整；仅4款活动商品包装费由1元变为免收，其余规则不变。", "",
             "## 整单活动分组", "", table(display(summary)), "",
             "期间长度不同，比较每单金额；总销量不能直接比较。全部行是小计，不与分组行重复相加。包装费、活动支出是整单字段，不能全部分配给活动商品。", "",
             "## 有订单标记及同名活动原文的商品", "", table(product_summary), "",
             "关联表示订单标记和同名购买活动同时存在，不等于商品级核销ID证明。最后一列仅为当前购买单位数乘用户提供的1元收费规则的静态恢复情景，不是实测损失，也不是恢复收费后的收益预测。",
             "缺少商品级包装费拆分；混合订单仍可收取其他商品的包装费。商品别名是否属于同一活动仍需核实，不把所有双人餐自动归为参加活动。", "",
             "## 与补充价格规则不同的活动记录", "", table(details.loc[details["规则差异"].ne(""), ["订单编号", "商品名称", "规则差异", "活动原文"]]), "",
             "原始活动信息保留，不覆盖。用户更正鳗鱼套餐无加价原价42元，猪排套餐40元。鳗鱼加价款保留原文商家承担，不固定为16.2或18元；仅核验价格关系，不推断加价项优惠机制。不据加价金额推断具体选菜，不改变已有成本区间。剩余差异仍需核实。", "",
             "## 有活动标记但无已关联目标商品的订单", "", table(unresolved), "",
             "## 每日订单与日报差额", "", table(display(exceptions)), "",
             "差额方向为订单汇总减日报；表为空表示逐日三项对平。若非空，则订单分组仅解释订单报表，不宣称完整分解日报差异。", "",
             "## 结论边界", "",
             "活动前后变化同时受商品结构、客群、日期和其他因素影响，不是活动增量效果。活动支出包括满减、配送优惠等，不等于神抢手专属成本。不将售价或订单商品描述单价当作商家到账。",
             "后续优先核对规则差异及未关联订单，再比较相同商品和可比星期的表现；不据此直接推断应退出活动。", "",
             "## 全部候选条目追溯", "", table(display(details))]
    path = PROJECT_DIR / "学习输出/美团7月神抢手活动前后核对.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(table(display(summary)))
    print(table(product_summary))
    print('unresolved',len(unresolved),'rule_difference',details["规则差异"].ne("").sum(),'daily_exceptions',len(exceptions))
    print(table(display(exceptions)))
    print(path)
    return summary, details


if __name__ == "__main__":
    main()
