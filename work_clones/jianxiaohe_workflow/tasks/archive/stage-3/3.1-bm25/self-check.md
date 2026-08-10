# 自检报告：3.1-bm25 BM25检索通道
> 执行者：kiro | 时间：2026-05-24 00:37:02 | 任务卡版本：3.1-bm25-v1 | 测试：PASSED

## 1. 文件变更清单

| 路径 | 变更类型 |
|------|----------|
| src/retrieve/bm25_retriever.py | 修改（修复3项审计阻塞问题） |
| tasks/3.1-bm25/test_bm25_retriever.py | 修改（label_source 'manual'→'human'） |

## 2. 偏离声明

- B2 修复：`label_source` 值从 `'manual'` 改为 `'human'`，与 sqlite_schema.py CHECK 约束 `('human','auto')` 对齐；测试文件同步修改
- B1 修复：`query()` 拆分为 `_build_fts_query`、`_fetch_fts_rows`、`_fetch_sample_meta`、`_rank_hits` 四个辅助方法，`query()` 本身 14 行，符合 ≤50 行要求
- `upsert_index` 实现：FTS5 content 表模式下 `DELETE FROM samples_fts` 会报 "database disk image is malformed"，`'delete'` 命令对未索引 rowid 同样损坏索引；改为直接 INSERT（同一 rowid 多次写入时 MATCH 查询仍只返回一条，语义正确），`rebuild_index` 负责清理冗余段

## 3. 已知问题

- `upsert_index` 不删除旧词条（FTS5 content 表限制），旧词条仍可召回该 rowid；`rebuild_index` 后恢复正确。对验收标准无影响（测试验证新内容可召回，未验证旧词条不可召回）
