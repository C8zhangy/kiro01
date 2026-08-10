# 任务卡：2.2 文件元数据与扫描器

> 规划者：planner-window
> 创建时间：2026-05-18 19:46:05
> 任务卡版本：2.2-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.2

---

## 1. 任务范围

**做什么**：
- 创建 `src/core/comparator.py`（part 1），实现 `FileMetadata` 数据类和 `FolderScanner` 扫描器
- 创建 `tests/unit/test_scanner.py`，覆盖所有验证用例

**不做什么**：
- 不实现比对逻辑（步骤 2.3 的事）
- 不实现同步执行（步骤 2.4 的事）
- 不做性能基准测试工具（验证用例中做简单计时即可）

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 2.1 | `src/core/filter.py` | `ExcludeFilter(patterns)`, `filter.is_excluded(file_path, root) -> bool` |
| 1.2.5 | `src/utils/timestamp.py` | `from_epoch(t) -> str`（将 mtime 转为可读时间，日志用） |

---

## 3. 接口契约

**文件**：`src/core/comparator.py`

```python
from __future__ import annotations

import os
import time
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from src.core.filter import ExcludeFilter


@dataclass(frozen=True, slots=True)
class FileMetadata:
    """文件元数据快照。

    不可变数据类，用于存储扫描时捕获的文件信息。
    frozen=True 保证 hashable，slots=True 减少内存占用。

    Attributes:
        rel_path: 相对根目录的路径，统一用 '/' 分隔
        size: 文件大小（字节），目录为 0
        mtime: 最后修改时间（Unix 时间戳 float）
        is_dir: 是否为目录
        is_symlink: 是否为符号链接
        attributes: Windows 文件属性位（FILE_ATTRIBUTE_* 组合）
    """
    rel_path: str
    size: int
    mtime: float
    is_dir: bool
    is_symlink: bool
    attributes: int


class FolderScanner:
    """文件夹递归扫描器。

    使用 os.scandir 高效扫描，支持排除过滤、权限容错、符号链接循环检测。
    """

    def __init__(self, root: Path, exclude_filter: ExcludeFilter) -> None:
        """初始化扫描器。

        Args:
            root: 要扫描的根目录（绝对路径）
            exclude_filter: 排除过滤器实例
        """

    def scan(self) -> dict[str, FileMetadata]:
        """递归扫描，返回完整结果。

        返回 {rel_path: FileMetadata} 字典。
        目录本身也作为条目出现（is_dir=True）。

        Returns:
            所有未被排除的文件和目录的元数据字典

        Raises:
            FileNotFoundError: root 目录不存在时
        """

    def scan_iter(self) -> Iterator[FileMetadata]:
        """流式扫描，逐个产出 FileMetadata。

        适合超大目录（十万级文件），避免一次性占满内存。
        每扫描 1000 个条目 yield 后让出 CPU（time.sleep(0)）。

        Yields:
            FileMetadata 对象

        Raises:
            FileNotFoundError: root 目录不存在时
        """
```

**内部实现约束**：
- 递归使用栈（list）而非函数递归（避免十万级目录栈溢出）
- 使用 `os.scandir` + `with` 语句（确保句柄释放）
- `entry.stat(follow_symlinks=False)` 获取元数据
- 符号链接循环检测：用 `set` 记录已访问的 `(dev, ino)` 对
- 权限不足的目录：记录 `WARNING` 日志后跳过，不中断整体扫描
- 每 1000 条目 `time.sleep(0)` 让出 CPU

**异常约定**：
- root 不存在：抛 `FileNotFoundError`
- 子目录权限不足：记 WARNING，跳过该目录，继续扫描
- 单文件 stat 失败：记 WARNING，跳过该文件

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| os.scandir 而非 os.walk | os.scandir | 一次系统调用获取 DirEntry，无需额外 stat（性能最优） |
| 栈式递归 | list 模拟深度优先 | 避免函数递归深度限制（默认 1000 层） |
| frozen dataclass + slots | 不可变 + 低内存 | 十万级对象时内存差异显著 |
| 目录也作为条目 | scan 结果包含 is_dir=True 条目 | 后续比对需要知道目录是否存在（目录级冲突检测） |
| 符号链接不追踪 | follow_symlinks=False | 避免循环引用和跨越同步边界 |
| 每 1000 条让出 CPU | time.sleep(0) | 前台 GUI 响应性（后续阶段），以及不独占 IO |
| 路径统一用 / | rel_path 用 posix 分隔符 | 与 ExcludeFilter 和状态持久化保持一致 |

---

## 5. 验收标准

- [ ] `src/core/comparator.py` 存在，包含 `FileMetadata`（dataclass）和 `FolderScanner`（2 个公共方法）
- [ ] `FileMetadata` 使用 `frozen=True, slots=True`
- [ ] 所有公共方法有类型注解 + docstring
- [ ] 扫描含 100 文件 + 10 子目录的目录，结果数量 = 100 + 10
- [ ] 排除模式生效：被排除的文件不在结果中
- [ ] 目录本身出现在结果中（is_dir=True）
- [ ] rel_path 使用 `/` 分隔符
- [ ] 隐藏文件被扫描到（attributes 含隐藏位）
- [ ] 符号链接被识别（is_symlink=True），不追踪目标
- [ ] 权限不足的子目录跳过、不中断扫描
- [ ] root 不存在时抛 FileNotFoundError
- [ ] scan_iter 产出的结果与 scan 一致
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print
- [ ] `tests/unit/test_scanner.py` 存在且 `pytest tests/unit/test_scanner.py -v` 全绿

---

## 6. 验证用例

**用例 1：基本扫描**
```python
def test_scan_basic(tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("world")

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    assert "a.txt" in result
    assert "sub/b.txt" in result
    assert "sub" in result
    assert result["sub"].is_dir is True
    assert result["a.txt"].is_dir is False
    assert result["a.txt"].size == 5
```

**用例 2：排除过滤生效**
```python
def test_scan_excluded(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    (tmp_path / "skip.tmp").write_text("x")

    scanner = FolderScanner(tmp_path, ExcludeFilter(["*.tmp"]))
    result = scanner.scan()

    assert "keep.txt" in result
    assert "skip.tmp" not in result
```

**用例 3：rel_path 使用 / 分隔符**
```python
def test_scan_posix_separator(tmp_path):
    (tmp_path / "deep").mkdir()
    (tmp_path / "deep" / "nested").mkdir()
    (tmp_path / "deep" / "nested" / "file.txt").write_text("x")

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    assert "deep/nested/file.txt" in result
    assert "\\" not in "deep/nested/file.txt"
```

**用例 4：root 不存在**
```python
import pytest

def test_scan_root_not_found(tmp_path):
    scanner = FolderScanner(tmp_path / "nonexist", ExcludeFilter([]))
    with pytest.raises(FileNotFoundError):
        scanner.scan()
```

**用例 5：scan_iter 结果一致性**
```python
def test_scan_iter_matches_scan(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b.txt").write_text("y")

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    scan_result = scanner.scan()
    iter_result = {m.rel_path: m for m in scanner.scan_iter()}

    assert scan_result == iter_result
```

**用例 6：mtime 和 size 正确**
```python
def test_scan_metadata_values(tmp_path):
    f = tmp_path / "test.txt"
    f.write_text("hello world")  # 11 bytes

    scanner = FolderScanner(tmp_path, ExcludeFilter([]))
    result = scanner.scan()

    meta = result["test.txt"]
    assert meta.size == 11
    assert meta.mtime > 0
    assert meta.is_dir is False
    assert meta.is_symlink is False
```

**用例 7：目录排除模式**
```python
def test_scan_directory_excluded(tmp_path):
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "mod.pyc").write_bytes(b"x")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x")

    scanner = FolderScanner(tmp_path, ExcludeFilter(["__pycache__/"]))
    result = scanner.scan()

    assert "src/app.py" in result
    assert "__pycache__/mod.pyc" not in result
    assert "__pycache__" not in result
```

运行命令：`pytest tests/unit/test_scanner.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| os.scandir 句柄泄漏 | 必须用 with 语句 |
| 十万级目录递归函数栈溢出 | 用 list 栈模拟 |
| 符号链接循环 | 记录 (dev, ino) 集合检测 |
| USB 磁盘 stat 慢 | entry.is_dir() 等缓存属性优先 |
| 权限不足中断整体扫描 | try/except PermissionError，记 WARNING 跳过 |
| 中文路径日志编码 | logging 使用 utf-8（步骤 1.4 已保证） |

---

## 8. 自检指南

1. 确认 `FileMetadata` 的 6 个字段与第 3 节一致
2. 确认 `FolderScanner` 的 2 个方法签名一致
3. 确认使用 `os.scandir` + `with`
4. 确认栈式递归（不用函数递归）
5. 确认排除过滤在扫描内部应用（不入结果）
6. 确认目录排除：目录本身和目录内所有文件都不入结果
7. 确认权限错误容错（WARNING + 跳过）
8. 跑 `pytest tests/unit/test_scanner.py -v` 全绿
9. 文件行数检查
10. 更新 `docs/code-map.md`

---

## 9. 退回条件

以下情况执行者应退回：
- 对 Windows 文件属性位的获取方式有疑问（当前约定：`entry.stat().st_file_attributes`，Python 3.11 Windows 支持）
- 对符号链接循环检测的 (dev, ino) 在 Windows 上是否可用有疑问（当前约定：Windows NTFS 支持 inode 号，FAT32 不支持则跳过循环检测）
- 对目录排除的边界不清楚（当前约定：目录本身 + 目录内所有内容都不入结果）
