# 任务卡：4.2-json-trace JSON trace输出
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 01:14:53 | 版本：4.2-json-trace-v1
> 对应：automation/docs/dev-steps/stage-4-output.md 步骤 4.2

---

## 1. 任务范围

**做什么**：
- 新建 `src/io_layer/sidecar_json_writer.py`
- 输出文件名格式 `[YYYYMMDD_HHMMSS]原文件名.监小盒.json`
- 每行必含摘要 trace（HR-3）：row_index / level / label / confidence / topk_ids / main_score
- 详细 trace 按 `trace_level` 分层：summary（默认，仅 confidence < 85 出详细）/ full（全量）
- `*决策依据` 内容遵循 §8.4 格式
- 使用 AtomicWriter 实现 .tmp → os.replace 原子写入

**不做什么**：
- 不修改 trace_builder / confidence_policy 等上游模块
- 不实现 xlsx 输出（4.1 已完成）
- 不处理 settings.toml 解析（config_loader 已有）

---

## 2. 依赖检查

| 依赖步骤 | 模块 | 需要的接口 |
|-----------|------|-----------|
| 3.4 | decision/trace_builder.py | `build_trace(...) -> DecisionTrace` |
| 4.1 | io_layer/sidecar_xlsx_writer.py | `RowDecision` 数据类（复用结构参考） |
| 1.1 | bootstrap/config_loader.py | settings 中 `trace_level: str` 字段 |
| 1.3 | bootstrap/atomic_writer.py | `AtomicWriter(target_path)` 上下文管理器 |

---

## 3. 接口契约

```python
# src/io_layer/sidecar_json_writer.py

from pathlib import Path
from dataclasses import dataclass
from typing import Sequence

@dataclass(frozen=True)
class JsonTraceRow:
    """单行 JSON trace 记录。"""
    row_index: int          # 1-based 行号
    level: str              # "high" | "medium" | "low" | "blank"
    label: str | None       # 输出标签
    confidence: int         # 0-100
    topk_ids: tuple[str, ...]  # Top-K sample_id
    main_score: float       # 主要相似分数（RRF top1 分数）
    trace_text: str         # *决策依据 列内容（§8.4 格式）
    detail: dict | None     # 详细 trace（受 trace_level 控制，可为 None）


@dataclass(frozen=True)
class JsonWriteResult:
    """JSON trace 写入结果。"""
    output_path: Path
    total_rows: int
    detail_rows: int        # 含详细 trace 的行数


def write_sidecar_json(
    source_path: Path,
    rows: Sequence[JsonTraceRow],
    trace_level: str,
    output_dir: Path,
) -> JsonWriteResult:
    """
    将决策 trace 写入边车 JSON 文件。

    Args:
        source_path: 原始 xlsx 路径（用于生成输出文件名）。
        rows: 全部行的 trace 数据。
        trace_level: "summary" | "full"。
        output_dir: 输出目录（03 打标分类/）。

    Returns:
        JsonWriteResult。

    Raises:
        ValueError: trace_level 非法。
        OSError: 磁盘写入失败。
    """
    ...


def _build_output_filename(source_path: Path) -> str:
    """生成 [YYYYMMDD_HHMMSS]原文件名.监小盒.json。"""
    ...


def _should_include_detail(confidence: int, trace_level: str) -> bool:
    """判断是否输出详细 trace。summary 模式仅 confidence < 85 输出。"""
    ...
```

**JSON 输出结构**：

```json
{
  "source_file": "原文件名.xlsx",
  "generated_at": "2026-05-24T01:14:53+08:00",
  "trace_level": "summary",
  "total_rows": 150,
  "rows": [
    {
      "row_index": 5,
      "level": "high",
      "label": "工资收入",
      "confidence": 95,
      "topk_ids": ["s_001", "s_002", "s_003"],
      "main_score": 0.82,
      "trace_text": "相似: 张三/工商银行/工资(95%) + 李四/建行/工资(92%)",
      "detail": null
    }
  ]
}
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| trace_level 阈值 | confidence < 85 出详细 | PRD §8.5 明确规定 | 不可与 DecisionTrace.level 阈值混淆（71/40 是层级分界，85 是 trace 详细度分界） |
| 原子写入方式 | 复用 AtomicWriter | 已有实现，.tmp+os.replace+线程安全 | AtomicWriter 写 bytes，需 json.dumps().encode("utf-8") |
| detail 字段内容 | 各通道得分+候选明细 dict | 调试审计需要完整上下文 | summary 模式高置信行 detail 必须为 null，不可为空 dict |
| 文件名时间戳 | 与 xlsx 边车保持同一时间戳 | 用户可配对查看 | 需从调用方传入或从 source_path 推导，不可各自取时间 |

---

## 5. 验收标准

- [ ] `write_sidecar_json` 输出文件可被 `json.loads()` 正常解析
- [ ] 顶层结构含 `source_file` / `generated_at` / `trace_level` / `total_rows` / `rows`
- [ ] `rows` 为数组，长度等于处理行数
- [ ] 每行至少含摘要字段：row_index / level / label / confidence / topk_ids / main_score / trace_text
- [ ] trace_level="summary" 时 confidence ≥ 85 的行 `detail` 为 null
- [ ] trace_level="summary" 时 confidence < 85 的行 `detail` 非 null 且含通道明细
- [ ] trace_level="full" 时所有行 `detail` 非 null
- [ ] trace_text 格式遵循 §8.4（L1 规则格式 / L2 高置信相似格式 / L2 低置信空 / 原表预填）
- [ ] 输出文件名格式为 `[YYYYMMDD_HHMMSS]原文件名.监小盒.json`
- [ ] 使用 AtomicWriter 写入，异常时无残留 .tmp 文件
- [ ] trace_level 非 "summary"/"full" 时抛出 ValueError

---

## 6. 测试要点

- 正常流：3 行数据，trace_level="summary"，验证高/低置信行 detail 分布
- 正常流：trace_level="full"，验证所有行均含 detail
- 边界：0 行数据 → 输出 rows 为空数组
- 边界：confidence 恰好 = 85 → summary 模式无 detail
- 边界：confidence = 84 → summary 模式有 detail
- 异常：trace_level="invalid" → ValueError
- 原子性：模拟写入中断 → 无残留 .tmp，目标文件不存在
- 文件名：含中文/空格的原文件名 → 输出文件名正确
- JSON 编码：trace_text 含特殊字符（引号/换行）→ 合法 JSON
