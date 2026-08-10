# 自检报告：2.3-feature 特征工程
> 执行者：kiro | 时间：2026-05-23 23:57:56 | 任务卡版本：2.3-feature-v1 | 测试：PASSED

## 1. 文件变更清单

| 路径 | 变更类型 |
|------|---------|
| src/feature/__init__.py | 新建 |
| src/feature/cell_type_probe.py | 新建 |
| src/feature/freetext_builder.py | 新建 |
| src/feature/entity_extractor.py | 新建 |
| src/feature/counterparty_hash.py | 新建 |
| src/feature/amount_bucket.py | 新建 |
| src/feature/feature_row.py | 新建 |
| tests/test_feature.py | 新建+补充（CARD_NO×3、ACCOUNT_NO×3、SERIAL_NO×3、FREETEXT×3、SEQUENCE×3） |

## 2. 偏离声明

任务卡接口契约中 `SELECT label, keywords FROM samples`，实际 samples 表无 `label`/`keywords` 列，使用 `label_type`/`label_info` 替代（与 sqlite_schema.py 实际 DDL 一致）。

## 3. 已知问题

无
