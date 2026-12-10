# 公开发布检查清单中文版

## 发布前检查

- [ ] 将平台名称、门店编号、订单编号和文件路径替换为匿名标签。
- [ ] 删除原始 Excel/CSV 报表、客户信息、账单标识以及包含敏感信息的截图。
- [ ] 创建一份列结构相同的合成数据集或聚合示例数据集。
- [ ] 为订单、商品、结算、推广和费用增加简短的数据字典。
- [ ] 在 `README` 中增加公开演示的运行方法。
- [ ] 确认所有数字都明确标记为匿名、历史或合成数据。
- [ ] 完整业务工作簿和原始报表继续保存在本地，不公开。

## 推荐的公开仓库结构

```text
restaurant-operations-analytics/
  README.md
  case-study.md
  data_dictionary.md
  requirements.txt
  src/
    ingestion/
    modeling/
    validation/
  dashboard/
  tests/
  sample_data/
  screenshots/
```

## 截图中应该展示什么

建议使用干净的看板页面，展示：

- 每日营业订单数；
- 扣除共同费用前的平台余额；
- 单笔贡献或贡献区间；
- 清晰可见的数据质量状态；
- 简短的假设说明。

不要展示原始订单号、门店编号、客户姓名或平台账户隐私信息。

## 建议补充到作品集的内容

1. 使用 DuckDB 或 PostgreSQL 编写核心对账查询的 SQL 版本。
2. 基于匿名模型输出制作一个 Power BI 或 Tableau 管理层看板。
3. 制作一页 PDF 案例研究，包含三张截图和简短的方法说明。
4. 增加 GitHub Actions，让每次代码修改都自动运行公开测试。
