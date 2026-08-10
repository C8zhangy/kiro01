# Stage 4：输出层（Output Layer）

> 目标：边车副本完整输出，含置信度/条件格式/JSON trace
> 预计周期：W4
> PRD 对应：§4.2 输出 + §8 置信度与色彩规范 + §6.8 FR-DEDUP + §6.12 FR-SAMPLE

---

## 步骤 4.1 边车 xlsx 写入

**范围**：
- 实现 `io_layer/sidecar_xlsx_writer.py`：
  - 输出文件命名：`[YYYYMMDD_HHMMSS]原文件名.监小盒.xlsx`（§4.2）
  - 输出目录：`03 打标分类/`
  - 原文件备份到 `02 原始文件/`（FR-STOR-02）
  - `*交易类型` 和 `*交易信息` 精确匹配填值（FR-STOR-07）
  - `*置信度` 和 `*决策依据` 在副本末尾追加新列（FR-STOR-07）
  - 条件格式 4 档颜色覆盖 `*置信度` 整列（§8.3）：
    - 85-100 浅蓝 #DCE6F1
    - 70-84 浅绿 #C6EFCE
    - 40-69 黄色 #FFEB9C
    - 0-39 浅红 #FFC7CE
  - 非目标工作表原样保留（§4.1.2）
  - 已标列非空时保留原值，置信度写 -1（§6.12.2）
  - 灰色 D9D9D9 行整行跳过（§6.12.2）
  - .tmp → os.replace 原子写入（HR-4）
  - 原表一字节不改（HR-1）

**验收要点**：
- 输出 xlsx 能用 Excel 正常打开
- 条件格式用 CellIsRule 覆盖整列（非逐格染色）（HR-7）
- 原表 MD5 不变
- 已有值行置信度 = -1
- 文件名格式正确含时间戳

**依赖**：2.1, 3.4, 1.3

---

## 步骤 4.2 JSON trace 输出

**范围**：
- 实现 `io_layer/sidecar_json_writer.py`：
  - 输出文件：`[YYYYMMDD_HHMMSS]原文件名.监小盒.json`
  - 每行必有摘要 trace（HR-3）：行号、决策层级、标签、置信度、Top-K ID、主要分数
  - 详细 trace 按 settings.toml `trace_level` 控制（§8.5）：
    - "summary"（默认）：仅置信度 < 85 的行记录详细
    - "full"：全量
  - `*决策依据` 列内容格式（§8.4）
  - .tmp → os.replace 原子写入

**验收要点**：
- JSON 可解析，结构含 rows 数组
- 每行至少有摘要字段
- trace_level="summary" 时高置信行无详细 trace
- 决策依据格式与 §8.4 一致

**依赖**：3.4, 4.1

---

## 步骤 4.3 去重引擎与样本入库

**范围**：
- 实现 `dedup/dedup_engine.py`：
  - 去重键命中历史 → 老记录进 sample_revision_log → 删老 → 插新（FR-DEDUP-04）
  - revision_log 含 old_sample_json 完整快照（§11）
  - label_source 判定（§6.12.1）：human / auto
  - 系统→人工覆盖需标记（返回需确认列表）
- 实现 `dedup/revision_log.py`：revision_log 写入封装
- 实现 `persistence/repo_samples.py`：samples 表 CRUD
- 实现 `persistence/repo_entity_dict.py`：entity_dict 表操作
- 实现 `persistence/repo_periodic_cache.py`：periodic_cache 表操作
- 实现 `persistence/repo_task_history.py`：task_history 表写入
- 实现 `persistence/repo_decision_log.py`：decision_log 表写入
- 样本入库后索引增量更新：FTS5 + 实体词典追加重建 + 周期缓存更新（FR-RETRIEVE-13）
- import_batch_id 格式 YYYYMMDD_HHMMSS_序号（FR-REV-01）
- 标签编号冲突检测（FR-LABEL-03）：同编号不同文字 → 拒绝

**验收要点**：
- 重复导入同数据 → 覆盖，revision_log 有记录
- label_source 正确判定
- 标签冲突检测生效
- 入库后 FTS5 索引包含新样本
- import_batches 表有正确记录

**依赖**：2.4（dedup_key_builder）, 3.1（FTS5 索引更新）, 1.3

---
