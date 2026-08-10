# 任务卡：4.1-sidecar-xlsx 边车xlsx写入
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 01:08:54 | 版本：4.1-sidecar-xlsx-v1
> 对应：docs/dev-steps 步骤 4.1

## 1. 任务范围

**做什么**：
- 实现 `src/io_layer/sidecar_xlsx_writer.py`
- 复制原工作簿，仅修改目标工作表的标注列
- 精确匹配填写 `*交易类型`、`*交易信息`；末尾追加 `*置信度`、`*决策依据`
- 条件格式 4 档颜色覆盖 `*置信度` 整列
- 已标列非空保留原值，置信度写 -1；灰色行整行跳过
- 原文件备份到 `02 原始文件/`，输出到 `03 打标分类/`
- .tmp + os.replace 原子写入

**不做什么**：
- 不负责分类/决策逻辑
- 不负责目录创建（storage_init 已处理）
- 不修改原表任何内容

## 2. 依赖检查

| 依赖步骤 | 提供的接口/数据 | 用途 |
|----------|----------------|------|
| 2.1 sheet_identifier | `SheetIdentifyResult`（target_sheet, header_row, data_start_row） | 定位目标工作表和起始行 |
| 3.4 column_identifier | `ColumnIdentifyResult`（matches: list[ColumnMatch]） | 定位 *交易类型/*交易信息 列索引 |
| 1.3 atomic_writer | `atomic_write(path, write_fn)` | 原子写入保障 |
| — config_loader | `AppConfig.paths.base_dir` | 获取 02/03 输出路径 |

## 3. 接口契约

```python
"""src/io_layer/sidecar_xlsx_writer.py — 边车xlsx写入"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from openpyxl import Workbook

@dataclass(frozen=True)
class RowDecision:
    """单行决策结果，由上游决策模块填充。"""
    row_index: int          # 数据行号（1-based，对应 openpyxl 行号）
    label: str              # 交易类型
    info: str               # 交易信息
    confidence: int         # 0-100 整数
    trace: str              # 决策依据摘要

@dataclass(frozen=True)
class SidecarWriteResult:
    """写入结果。"""
    output_path: Path       # 输出文件完整路径
    backup_path: Path       # 原文件备份路径
    rows_written: int       # 实际写入行数
    rows_skipped: int       # 跳过行数（灰色+已标）

def write_sidecar_xlsx(
    source_path: Path,
    decisions: list[RowDecision],
    target_sheet_name: str,
    header_row: int,
    data_start_row: int,
    col_type_idx: int,
    col_info_idx: int,
    base_dir: Path,
) -> SidecarWriteResult:
    """
    将决策结果写入边车xlsx副本。

    Args:
        source_path: 原始xlsx文件路径
        decisions: 各行决策列表
        target_sheet_name: 目标工作表名称
        header_row: 表头行号（1-based）
        data_start_row: 数据起始行号（1-based）
        col_type_idx: *交易类型 列索引（1-based）
        col_info_idx: *交易信息 列索引（1-based）
        base_dir: 项目根目录（含 02/03 子目录）

    Returns:
        SidecarWriteResult

    Raises:
        FileNotFoundError: 源文件不存在
        PermissionError: 文件被占用
    """
    ...

def _is_grey_row(ws, row: int) -> bool:
    """判断行是否为灰色 D9D9D9 填充（任一单元格匹配即为灰色行）。"""
    ...

def _has_existing_label(ws, row: int, col_type_idx: int) -> bool:
    """判断该行 *交易类型 是否已有非空值。"""
    ...

def _apply_confidence_conditional_format(ws, col_letter: str, data_start_row: int, data_end_row: int) -> None:
    """对 *置信度 列应用 4 档 CellIsRule 条件格式。"""
    ...

def _generate_output_filename(source_path: Path) -> str:
    """生成输出文件名：[YYYYMMDD_HHMMSS]原文件名.监小盒.xlsx"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| xlsx操作库 | openpyxl | 已被 excel_reader 使用，支持条件格式 | load_workbook 需 keep_vba=False 避免损坏 |
| 条件格式方式 | CellIsRule 覆盖整列范围 | HR-7 要求非逐格染色 | 范围需含表头下方到最后数据行 |
| 原子写入 | 复用 atomic_writer | HR-4 要求，已有成熟实现 | 需确保 .tmp 与目标同分区 |
| 灰色行判定 | 检查行内单元格 fill.fgColor | §6.12.2 要求 | fgColor 可能是 theme/indexed 需归一化为 RGB |
| 已标行处理 | 保留原值 + 置信度 -1 | §6.12.2 要求 | -1 不参与条件格式着色，需确认 CellIsRule 范围包含 |
| 备份时机 | 写入前先 shutil.copy2 到 02 | FR-STOR-02 | 备份失败应中止写入 |

## 5. 验收标准

- [ ] 输出 xlsx 可被 Excel/WPS 正常打开，无损坏提示
- [ ] 输出文件名格式为 `[YYYYMMDD_HHMMSS]原文件名.监小盒.xlsx`
- [ ] 输出目录为 `{base_dir}/03 打标分类/`
- [ ] 原文件被复制到 `{base_dir}/02 原始文件/`，MD5 与源文件一致
- [ ] 原表（source_path）写入后 MD5 不变
- [ ] `*交易类型` 和 `*交易信息` 在正确列精确填值
- [ ] `*置信度` 和 `*决策依据` 追加在末尾新列，表头正确
- [ ] 非目标工作表内容、格式完全保留
- [ ] 灰色 D9D9D9 行整行跳过，不写入任何值
- [ ] 已标列非空行保留原值，置信度列写入 -1
- [ ] 条件格式使用 CellIsRule，4 档颜色正确，覆盖置信度整列范围
- [ ] 写入通过 .tmp + os.replace 完成
- [ ] 写入异常时 .tmp 被清理，原表和备份不受影响

## 6. 测试要点

- 正常写入：10行数据全部填值，验证输出文件可打开且值正确
- 灰色行跳过：含灰色行的输入，验证该行无写入
- 已标行保留：*交易类型非空行保留原值，置信度为-1
- 条件格式验证：打开输出文件检查4档颜色区间正确应用
- 非目标sheet保留：多sheet工作簿，非目标sheet内容不变
- 原表不变：写入前后源文件MD5一致
- 原子写入中断：模拟写入异常，验证无残留.tmp且原表完好
- 文件名时间戳：验证输出文件名含正确格式时间戳
- 备份完整性：02目录备份文件与原文件字节一致
