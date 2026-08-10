# 任务卡：3.1-bm25 BM25检索通道
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 00:11:56 | 版本：3.1-bm25-v1
> 对应：docs/dev-steps 步骤 3.1

## 1. 任务范围

**做什么**：
- 实现 `src/retrieve/bm25_retriever.py`，基于 SQLite FTS5 + jieba 分词的 BM25 检索
- jieba 异步预加载（不阻塞启动）
- FTS5 查询：freetext_concat → MATCH → Top-30，户类硬隔离
- label_source='auto' 样本 RRF 分数乘 0.7 防污染
- FTS5 索引增量更新 + 原子热替换（线程锁切指针）

**不做什么**：
- 不实现向量检索通道（步骤 3.2）
- 不实现 RRF 融合逻辑（步骤 3.3）
- 不修改 samples 表结构（已由 2.3 完成）

## 2. 依赖检查

| 依赖步骤 | 提供内容 | 接口/产物 |
|----------|----------|-----------|
| 2.3 sqlite_schema | FTS5 虚表 `samples_fts` 已建立 | `samples_fts(freetext_concat)` 虚表 |
| 2.4 storage_init | 数据库文件就绪，WAL 模式 | `get_db_path() -> Path` |
| 1.3 config_loader | 配置对象含检索相关参数 | `AppConfig.retrieve.bm25_top_k: int` |

## 3. 接口契约

```python
# src/retrieve/bm25_retriever.py
from __future__ import annotations
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import List

@dataclass(frozen=True)
class BM25Hit:
    """单条 BM25 召回结果。"""
    sample_id: int
    rank: int
    bm25_score: float
    label_source: str  # 'manual' | 'auto'

class BM25Retriever:
    """基于 FTS5 的 BM25 检索器。"""

    def __init__(self, db_path: Path) -> None:
        """初始化检索器，启动 jieba 异步预加载。"""
        ...

    def query(
        self,
        freetext_concat: str,
        subject_kind: str,
        top_k: int = 30,
    ) -> List[BM25Hit]:
        """
        执行 BM25 检索。
        - freetext_concat 为空时返回空列表
        - 户类硬隔离：仅返回 subject_kind 匹配的样本
        - label_source='auto' 的结果 bm25_score 乘 0.7
        """
        ...

    def tokenize(self, text: str) -> str:
        """jieba 分词，空格连接，供写入 FTS5 和查询使用。"""
        ...

    def upsert_index(self, sample_id: int, freetext_concat: str, subject_kind: str) -> None:
        """增量更新单条 FTS5 索引（DELETE+INSERT）。"""
        ...

    def rebuild_index(self, conn: sqlite3.Connection) -> None:
        """全量重建 FTS5 索引，原子热替换（线程锁切指针）。"""
        ...

    def _ensure_jieba_loaded(self) -> None:
        """等待 jieba 预加载完成（内部调用）。"""
        ...
```

```python
# jieba 预加载辅助
def _preload_jieba_async() -> threading.Thread:
    """后台线程加载 jieba 词典，不阻塞主线程。"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 分词方案 | jieba.cut(cut_all=False) 精确模式 | 银行流水短文本，精确模式召回更准 | 首次加载慢 ~1s，需异步预加载 |
| FTS5 tokenize | 写入/查询前统一 jieba 分词再空格拼接 | FTS5 内置 tokenizer 不支持中文 | 必须写入和查询用同一分词逻辑 |
| 索引热替换 | threading.Lock + 连接指针切换 | 避免重建期间阻塞查询 | 需确保旧连接无残留游标 |
| 防污染降权 | 查询后对 auto 结果乘 0.7 | 在 BM25 层完成，不侵入 RRF | 系数硬编码，后续可提至配置 |
| 户类隔离 | SQL WHERE subject_kind = ? | FTS5 表加辅助列或 JOIN samples 主表 | FTS5 content 表无该列时需 JOIN |

## 5. 验收标准

- [ ] `BM25Retriever(db_path)` 实例化不阻塞（jieba 后台加载）
- [ ] `tokenize("中国银行转账")` 返回空格分隔的分词结果
- [ ] `query("", "personal")` 返回空列表，无异常
- [ ] 写入 FTS5 后 `query(freetext, "personal")` 能召回对应样本
- [ ] personal 查询不返回 corporate 样本（户类隔离）
- [ ] corporate 查询不返回 personal 样本（反向验证）
- [ ] label_source='auto' 的 BM25Hit.bm25_score 已乘 0.7
- [ ] label_source='manual' 的分数不受影响
- [ ] `upsert_index` 能更新已有记录的 FTS5 内容
- [ ] `rebuild_index` 执行期间 `query` 不阻塞、不报错
- [ ] 并发调用 `query` 无死锁、无数据竞争
- [ ] top_k=30 时最多返回 30 条结果

## 6. 测试要点

- jieba 预加载完成前调用 query 能正常等待并返回结果
- 空字符串 / 纯空白 freetext_concat 走短路返回空列表
- 单条 upsert 后立即 query 可召回
- 批量 rebuild 后旧数据被新数据替换
- subject_kind 不匹配时结果为空
- auto 样本分数 = 原始 BM25 分数 × 0.7（浮点精度 1e-6）
- top_k 边界：库中不足 30 条时返回实际条数
- 多线程并发 query + upsert 无异常
- FTS5 特殊字符（引号、星号）不导致 SQL 注入或语法错误
