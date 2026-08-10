# 任务卡：2.1-excel-read Excel读取与工作表识别
> 规划者：kiro-opus-4.6 | 时间：2026-05-23 23:25:13 | 版本：2.1-excel-read-v1
> 对应：docs/dev-steps 步骤 2.1

## 1. 任务范围

**做什么**：
- `src/io_layer/excel_reader.py`：openpyxl 读取 .xlsx，格式校验，行数上限检查
- `src/io_layer/sheet_identifier.py`：工作表分类识别（分类打标/样本入库两种模式）
- 数据起始行自动定位（前5行扫描）
- 文件名中姓名抽取

**不做什么**：
- 不做数据解析/转换（属后续步骤）
- 不做 GUI 弹窗实现（仅抛异常/返回错误码，UI 层消费）
- 不做 .xls 兼容

## 2. 依赖检查

| 依赖步骤 | 提供接口 | 本步骤使用方式 |
|----------|----------|---------------|
| 1.1 config_loader | `load_config() -> AppConfig` | 读取配置（如行数上限阈值） |
| 1.2 logging_center | `get_logger(name) -> Logger` | 日志记录 |
| 1.3 sqlite_schema | 数据库表结构已就绪 | 本步骤不直接写库，但需确认表存在 |

## 3. 接口契约

```python
# src/io_layer/excel_reader.py

from pathlib import Path
from dataclasses import dataclass
from openpyxl import Workbook

@dataclass(frozen=True)
class ExcelReadResult:
    """Excel读取结果。"""
    workbook: Workbook
    file_path: Path
    extracted_name: str  # 从文件名抽取的姓名，无则空串

class ExcelFormatError(Exception):
    """非.xlsx格式。"""

class ExcelRowLimitError(Exception):
    """数据行≥50万。"""

class ExcelEmptyDataError(Exception):
    """数据行=0。"""

def read_excel(file_path: Path) -> ExcelReadResult:
    """读取.xlsx文件，校验格式/行数，抽取文件名姓名。"""
    ...

def extract_name_from_filename(file_path: Path) -> str:
    """从文件名中抽取姓名（§4.1.1规则）。"""
    ...
```

```python
# src/io_layer/sheet_identifier.py

from enum import Enum
from dataclasses import dataclass
from openpyxl import Workbook

class IdentifyMode(Enum):
    CLASSIFY = "classify"      # 分类打标模式
    SAMPLE_IMPORT = "sample"   # 样本入库模式

@dataclass(frozen=True)
class SheetIdentifyResult:
    """工作表识别结果。"""
    sheet_name: str
    header_row: int       # 表头所在行号(1-based)
    data_start_row: int   # 数据起始行号(1-based)

class NoTargetSheetError(Exception):
    """未找到目标工作表。"""

class MultipleTargetSheetError(Exception):
    """找到多个目标工作表。"""

def identify_target_sheet(workbook: Workbook, mode: IdentifyMode) -> SheetIdentifyResult:
    """识别目标工作表并定位数据起始行。"""
    ...

def locate_data_start_row(sheet, max_scan_rows: int = 5) -> tuple[int, int]:
    """扫描前max_scan_rows行，返回(header_row, data_start_row)。"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| Excel库 | openpyxl read_only模式 | 大文件内存可控，需求已指定 | read_only下不能访问merged_cells |
| 行数检测 | `ws.max_row` 快速估算 | 避免逐行遍历50万行 | max_row可能虚高，需验证实际数据行 |
| `*交易类型`匹配 | 精确字符串匹配列标题 | 需求明确为该列名 | 注意前后空格strip |
| 分类/样本模式区分 | 分类模式要求该列内容全空 | §4.1.2规定 | 部分填写视为非空 |
| 多表处理 | 0或>1均拒绝 | 需求明确 | 隐藏工作表是否参与扫描需确认 |

## 5. 验收标准

- [ ] 非.xlsx文件（.xls/.csv/.txt）→ 抛 ExcelFormatError
- [ ] 正常.xlsx成功读取，返回 ExcelReadResult
- [ ] 数据行=0 → 抛 ExcelEmptyDataError
- [ ] 数据行≥500,000 → 抛 ExcelRowLimitError
- [ ] 文件名含姓名时正确抽取（如"张三_流水.xlsx"→"张三"）
- [ ] 分类模式：含`*交易类型`列且该列为空的工作表被选中
- [ ] 分类模式：含`*交易类型`但已有内容的工作表被跳过
- [ ] 样本入库模式：含`*交易类型`列的工作表被选中（不论是否有内容）
- [ ] 0个目标表 → 抛 NoTargetSheetError
- [ ] 多个目标表 → 抛 MultipleTargetSheetError
- [ ] 表头在第1~5行任意位置均可正确定位
- [ ] data_start_row = header_row + 1

## 6. 测试要点

- 单工作表含`*交易类型`空列 → 分类模式成功
- 单工作表含`*交易类型`非空列 → 分类模式拒绝，样本模式成功
- 多工作表仅1个目标 → 成功
- 多工作表2个目标 → MultipleTargetSheetError
- 0个目标表 → NoTargetSheetError
- 表头在第1行/第3行/第5行 → 均正确定位
- .xls文件 → ExcelFormatError
- 空数据表 → ExcelEmptyDataError
- 超50万行 → ExcelRowLimitError
- 文件名"李四-2024账单.xlsx" → extracted_name="李四"
- 文件名无姓名"account.xlsx" → extracted_name=""
- 列标题含前后空格" *交易类型 " → 仍可匹配
