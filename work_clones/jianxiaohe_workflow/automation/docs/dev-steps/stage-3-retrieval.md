# Stage 3：检索引擎（Retrieval Engine）

> 目标：三路检索 + RRF 融合 + Top-K 投票，有样本时能产出标签
> 预计周期：W3
> PRD 对应：§5.1 决策链 + §6.6 FR-RETRIEVE + §6.7 FR-INFO

---

## 步骤 3.1 BM25 检索通道

**范围**：
- 实现 `retrieve/bm25_retriever.py`：
  - SQLite FTS5 + jieba 预分词（FR-RETRIEVE-01）
  - jieba 预加载：启动时异步加载，不阻塞（FR-SEC-08）
  - 查询：输入 freetext_concat → FTS5 MATCH → Top-30
  - 户类硬隔离：WHERE subject_kind = ?（FR-RETRIEVE-09）
  - label_source='auto' 的样本 RRF 分数乘 0.7（防污染规则）
- FTS5 索引增量更新（FR-RETRIEVE-13）
- 索引原子热替换（FR-RETRIEVE-12）：线程锁切指针

**验收要点**：
- jieba 分词后写入 FTS5，查询能召回相关样本
- 户类隔离：personal 查询不返回 corporate 样本
- 空 freetext_concat 不进召回（直接跳过）
- auto 样本分数已乘 0.7 权重

**依赖**：2.3, 2.4, 1.3

---

## 步骤 3.2 实体召回与周期召回通道

**范围**：
- 实现 `retrieve/entity_retriever.py`：
  - 输入 counterparty_hash + org_mentions → 查 entity_dict / samples 表 → Top-30（FR-RETRIEVE-03）
  - 户类硬隔离
- 实现 `retrieve/periodic_retriever.py`：
  - 输入 (account_no, counterparty_hash) → 查 periodic_cache 历史匹配 → Top-30（FR-RETRIEVE-04）
  - 户类硬隔离
- 两通道均支持 label_source='auto' 权重 0.7

**验收要点**：
- 同对手方出现 3+ 次时实体通道能召回（S-7）
- 周期通道能识别同(account, counterparty)的历史记录
- 无样本时两通道返回空列表不报错

**依赖**：3.1（共享 samples 表查询模式）, 2.4

---

## 步骤 3.3 RRF 融合

**范围**：
- 实现 `retrieve/rrf_fuser.py`：
  - 三路结果合并：score(x) = Σ 1/(60 + rank_i(x))（FR-RETRIEVE-05）
  - 输出融合后 Top-30 候选列表
  - trace 记录每通道 Top-1 rank/score + Top-3 邻居 sample_id（FR-RETRIEVE-11）

**验收要点**：
- 三路结果正确融合，同一 sample 在多通道出现时分数累加
- 单通道返回空时不影响其他通道融合
- trace 数据结构包含通道名、rank、score、sample_id

**依赖**：3.1, 3.2

---

## 步骤 3.4 Top-K 投票与信息提炼

**范围**：
- 实现 `retrieve/topk_voter.py`：
  - K=7（可配 settings.toml）
  - 投票逻辑（§6.6.1 边界决策表完整实现）：
    - 候选 < 3 → 留空，置信度 0-39
    - 候选 3-6 → 按实际数计算，封顶 75
    - Top-1 RRF < min_rrf_score → 留空
    - 标签并列 → 留空，置信度 40-55
    - human vs auto 冲突 → human 优先；human 票少于 auto 时降 10 分
    - ≥ 5/7 一致 → 置信度 71-99
    - 3-4/7 → 置信度 40-70（留空）
- 实现 `decision/info_extractor.py`：
  - 参考 Top-1 邻居的 `*交易信息` 推断当前行应提取什么（FR-INFO-02）
  - 三级 fallback（FR-INFO-06）：(a) 邻居信息=对方名称→用当前行对方名称 (b) freetext/实体提取 (c) 留空
  - 绝不照抄邻居值（FR-INFO-02）
  - 邻居信息为空 → 当前行也留空（FR-INFO-05）
- 实现 `decision/confidence_policy.py`：置信度计算封装
- 实现 `decision/trace_builder.py`：摘要 trace 构建（HR-3）

**验收要点**：
- 边界决策表 7 种情况全覆盖
- 置信度计算与 PRD §8.2 一致
- info_extractor 不照抄邻居，从当前行提取
- trace 摘要含行号、层级、置信度、标签、Top-K ID

**依赖**：3.3, 2.3

---
