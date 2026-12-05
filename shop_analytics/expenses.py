from pathlib import Path
import pandas as pd


def read_promotion_daily(filtpath: Path) -> pd.DataFrame:
    # 读取"补充资料.xlsx"里面"每日推广费用"表格的数据
    data = pd.read_excel(
        filtpath,
        sheet_name="每日推广费用",
        header=3,#从0开始计数，表示Excel第4行是表头，跳过前面的标题和说明
        dtype={"门店编码": "string"},
    ).dropna(how="all")#只删除整行都为空的行，部分字段为空的记录仍需检查
    # 定义关键字段是哪些
    required = ["日期","门店编码","推广工具或项目","实际消耗金额"]
    # 找出缺失哪些关键字段
    missing = set(required) - set(data.columns)
    if missing:
        raise ValueError(f"推广费用缺少字段：{sorted(missing)}")
    if data.empty:
        raise ValueError("推广费用表没有数据")
    if data[required].isna().any().any():
        raise ValueError("推广费用存在关键字段空值")

    # 字段数据类型格式化
    data["日期"] = pd.to_datetime(data["日期"],errors="raise")
    data["实际消耗金额"] = pd.to_numeric(data["实际消耗金额"],errors="raise")
    # 检验实际消耗金额字段是否存在负数
    if data["实际消耗金额"].lt(0).any():
        raise ValueError("推广消耗存在负数，请核实是否为返还或录入错误")
    # 检查是否存在重复记录
    keys = ["门店编码","日期","推广工具或项目"]
    if data.duplicated(keys).any():
        raise ValueError("同一门店、日期和推广项目存在重复记录")
    # 获取每日推广费用汇总表格，因为推广方式有多种（淘宝闪购有魔方推广和斗金推广等），所以当天可能出现多条数据
    daily = (
        data.groupby(["门店编码","日期"],as_index=False)
        .agg(推广费用=("实际消耗金额","sum"))#按门店、日期汇总：以后同一天可能有多个推广项目，先相加成一天一行，才能与门店日表关联而不重复计算
        .rename(columns={"门店编码":"门店编号"})
    )

    return daily.sort_values(
        ["门店编号","日期"]
    ).reset_index(drop=True)#重置索引列并删除旧的索引列


"""合并门店日报表和推广费用表格"""
def merge_promotion(
        store_daily: pd.DataFrame,
        promotion_daily: pd.DataFrame,
)->pd.DataFrame:
    """以门店日表为基础，关联每日推广费用。"""
    return store_daily.merge(
        promotion_daily,
        on=["门店编号","日期"],#门店编号和日期都相同，才匹配
        how="left",#保留全部门店日表记录，关联对应费用
        validate="one_to_one",#要求两张表的关联键都唯一，防止关联后行数膨胀
        # 生成一个列叫"推广匹配状态"，标记每行是否匹配到费用，该列的值只能是left_only、right_only或者both
        indicator="推广匹配状态"
    )
"""
    left_only：该行的 key 只出现在左表
    right_only：该行的 key 只出现在右表
    both：该行的 key 在左右两张表中都存在"""


