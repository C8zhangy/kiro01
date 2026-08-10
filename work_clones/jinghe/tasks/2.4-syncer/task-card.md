# 任务卡：2.4 同步执行器：基础复制/删除

> 规划者：planner-window
> 创建时间：2026-05-18 20:20:32
> 任务卡版本：2.4-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.4

---

## 1. 任务范围

**做什么**：
- 创建 `src/core/syncer.py`（part 1），实现单文件级别的复制/删除/重命名/目录创建/目录删除
- 创建 `tests/unit/test_syncer.py`，覆盖所有验证用例
- 需要引入第三方依赖 `send2trash`（回收站删除）

**不做什么**：
- 不实现分块续传（步骤 2.5 的事）
- 不实现 Windows 属性保留（步骤 2.5 的事）
- 不实现符号链接复制（步骤 2.5 的事）
- 不集成到同步管理器（步骤 2.9 的事）

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 1.2 | `src/utils/paths.py` | `to_long_path(p) -> str` |

**新增第三方依赖**：
- `send2trash`：跨平台回收站删除
- 安装命令：`.venv/Scripts/pip install send2trash`

---

## 3. 接口契约

**文件**：`src/core/syncer.py`

```python
from __future__ import annotations

import os
import shutil
import logging
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Optional

from src.utils.paths import to_long_path


@dataclass
class SyncResult:
    """单次同步操作结果。

    Attributes:
        success: 操作是否成功完成
        bytes_copied: 已复制的字节数
        error: 失败时的异常对象，成功时为 None
        partial: 是否被中途停止（stop_flag 触发）
        offset: 中断时的文件偏移（用于续传）
    """
    success: bool
    bytes_copied: int = 0
    error: Optional[Exception] = None
    partial: bool = False
    offset: int = 0


class Syncer:
    """单文件级同步执行器。

    负责文件的复制、删除、重命名、目录管理。
    所有操作使用长路径前缀，支持 > 260 字符路径。
    所有异常被封装到 SyncResult.error 中，不抛出。
    """

    TMP_SUFFIX: str = ".镜合tmp"

    def __init__(
        self,
        delete_strategy: str = "recycle",
        chunk_size: int = 4 * 1024 * 1024,
    ) -> None:
        """初始化同步执行器。

        Args:
            delete_strategy: 删除策略 "recycle"（回收站）或 "permanent"（永久删除）
            chunk_size: 复制时的分块大小（字节），默认 4MB
        """

    def copy_file(
        self,
        src: Path,
        dst: Path,
        stop_flag: Optional[Event] = None,
    ) -> SyncResult:
        """复制单个文件（原子写入）。

        流程：
        1. 确保 dst 父目录存在
        2. 打开 src 读取，写入 dst.镜合tmp
        3. 每写一个 chunk 检查 stop_flag
        4. stop_flag 触发 → 保留 .镜合tmp，返回 partial=True
        5. 写完后 flush + fsync
        6. os.replace(.镜合tmp, dst) 原子替换

        Args:
            src: 源文件绝对路径
            dst: 目标文件绝对路径
            stop_flag: 可选的停止信号（threading.Event）

        Returns:
            SyncResult
        """

    def delete_file(self, path: Path) -> SyncResult:
        """删除单个文件。

        行为：
        - recycle 模式：send2trash（移入回收站）
        - permanent 模式：os.unlink（永久删除）
        - 只读文件：先去除只读属性再删除

        Args:
            path: 要删除的文件绝对路径

        Returns:
            SyncResult（success=True/False）
        """

    def rename(self, src: Path, dst: Path) -> SyncResult:
        """重命名/移动文件。

        使用 os.replace 实现（同卷内原子操作）。
        dst 父目录不存在时自动创建。

        Args:
            src: 原路径
            dst: 新路径

        Returns:
            SyncResult
        """

    def make_dir(self, path: Path) -> SyncResult:
        """创建目录（含父目录）。

        等价于 Path.mkdir(parents=True, exist_ok=True)。

        Args:
            path: 要创建的目录路径

        Returns:
            SyncResult
        """

    def remove_dir(self, path: Path, recursive: bool = False) -> SyncResult:
        """删除目录。

        行为：
        - recursive=False：仅删空目录（os.rmdir）
        - recursive=True + recycle：整个目录移入回收站
        - recursive=True + permanent：shutil.rmtree

        Args:
            path: 要删除的目录路径
            recursive: 是否递归删除非空目录

        Returns:
            SyncResult
        """
```

**异常约定**：
- 所有方法捕获 `OSError` / `PermissionError` / `send2trash` 异常
- 异常封装进 `SyncResult.error`，`success=False`
- **绝不抛出异常到调用方**（调用方通过 result.error 检查）

**内部实现约束**：
- 所有路径操作前先 `to_long_path()` 转换
- 文件打开用二进制模式 `'rb'` / `'wb'`
- 写入后 `f.flush()` + `os.fsync(f.fileno())`
- 只读文件删除前 `os.chmod(path, stat.S_IWRITE)`
- `.镜合tmp` 后缀必须加入项目的默认排除规则（在 config/app.toml 中已有 `*.tmp`，但 `.镜合tmp` 不匹配 `*.tmp`，需要在默认排除模式中追加 `*.镜合tmp`）

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 原子写入策略 | .镜合tmp + os.replace | 中途断电/崩溃不损坏目标文件 |
| 临时文件后缀 | `.镜合tmp` | 中文标识易辨认；不与常见 .tmp 混淆 |
| send2trash 兜底 | send2trash 失败时 fallback 到 permanent + 记 WARNING | 外挂硬盘可能无回收站 |
| chunk_size 4MB | 平衡内存占用和系统调用频率 | SSD 上 4MB 是 sweet spot |
| 异常不抛出 | 封装到 SyncResult | 批量同步时单个失败不中断整体 |
| stop_flag 每 chunk 检查 | threading.Event | 响应速度 = 1 chunk 时间（4MB/SSD ≈ 毫秒级） |

---

## 5. 验收标准

- [ ] `src/core/syncer.py` 存在，包含 `SyncResult`（dataclass）和 `Syncer`（5 个公共方法）
- [ ] 所有公共方法有类型注解 + docstring
- [ ] 复制小文件（1KB），目标位置出现，内容一致，result.success=True
- [ ] 复制过程中目标位置只有 `.镜合tmp`，完成后才出现最终文件
- [ ] 复制后 `.镜合tmp` 不残留
- [ ] 删除文件（permanent 模式）后文件不存在
- [ ] 删除文件（recycle 模式）后文件不存在，result.success=True
- [ ] 只读文件也能被删除
- [ ] 重命名文件成功，原位置没有、新位置有
- [ ] 创建嵌套目录 a/b/c/ 一次成功
- [ ] 已存在的目录再次 make_dir 不报错
- [ ] stop_flag 触发后返回 partial=True，.镜合tmp 保留
- [ ] 长路径（> 260 字符）文件能正常复制
- [ ] 源文件不存在时 result.success=False，result.error 为 FileNotFoundError
- [ ] 文件被占用时 result.success=False，result.error 为 PermissionError
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print
- [ ] `tests/unit/test_syncer.py` 全绿

---

## 6. 验证用例

**用例 1：基本复制**
```python
def test_copy_basic(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("hello")
    dst = tmp_path / "b.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert r.bytes_copied == 5
    assert dst.read_text() == "hello"
    assert not (tmp_path / "b.txt.镜合tmp").exists()
```

**用例 2：复制到不存在的目录（自动创建父目录）**
```python
def test_copy_creates_parent(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("x")
    dst = tmp_path / "sub" / "deep" / "b.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
    assert dst.exists()
```

**用例 3：stop_flag 中止**
```python
def test_copy_stoppable(tmp_path):
    src = tmp_path / "big.bin"
    src.write_bytes(b"x" * (10 * 1024 * 1024))  # 10MB
    stop = Event()
    stop.set()  # 立即停止
    r = Syncer(chunk_size=1024).copy_file(src, tmp_path / "dst.bin", stop_flag=stop)
    assert r.partial
    assert (tmp_path / "dst.bin.镜合tmp").exists()
    assert not (tmp_path / "dst.bin").exists()
```

**用例 4：删除 permanent**
```python
def test_delete_permanent(tmp_path):
    p = tmp_path / "x.txt"
    p.write_text("x")
    r = Syncer(delete_strategy="permanent").delete_file(p)
    assert r.success
    assert not p.exists()
```

**用例 5：删除只读文件**
```python
import stat

def test_delete_readonly(tmp_path):
    p = tmp_path / "readonly.txt"
    p.write_text("x")
    p.chmod(stat.S_IREAD)
    r = Syncer(delete_strategy="permanent").delete_file(p)
    assert r.success
    assert not p.exists()
```

**用例 6：重命名**
```python
def test_rename(tmp_path):
    src = tmp_path / "old.txt"
    src.write_text("hello")
    dst = tmp_path / "new.txt"
    r = Syncer().rename(src, dst)
    assert r.success
    assert not src.exists()
    assert dst.read_text() == "hello"
```

**用例 7：创建嵌套目录**
```python
def test_make_dir_nested(tmp_path):
    target = tmp_path / "a" / "b" / "c"
    r = Syncer().make_dir(target)
    assert r.success
    assert target.is_dir()
```

**用例 8：删除空目录**
```python
def test_remove_empty_dir(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    r = Syncer(delete_strategy="permanent").remove_dir(d)
    assert r.success
    assert not d.exists()
```

**用例 9：源不存在**
```python
def test_copy_src_missing(tmp_path):
    r = Syncer().copy_file(tmp_path / "nope.txt", tmp_path / "dst.txt")
    assert not r.success
    assert isinstance(r.error, FileNotFoundError)
```

**用例 10：长路径**
```python
def test_copy_long_path(tmp_path):
    deep = tmp_path
    for i in range(15):
        deep = deep / ("long_dir_name_" + str(i) * 10)
    deep.mkdir(parents=True)
    src = tmp_path / "src.txt"
    src.write_text("ok")
    dst = deep / "x.txt"
    r = Syncer().copy_file(src, dst)
    assert r.success
```

运行命令：`pytest tests/unit/test_syncer.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| os.replace 跨卷不原子 | 本项目同步场景为同机不同文件夹，通常同卷；跨卷场景步骤 2.5 处理 |
| send2trash 外挂硬盘失败 | 捕获异常，fallback permanent 删除 + 记 WARNING |
| `.镜合tmp` 被 watchdog 监控 | 必须在默认排除规则中加入 `*.镜合tmp` |
| 复制大文件期间断电 | .镜合tmp 残留，下次由步骤 2.5 续传处理 |
| Windows 只读文件不能直接删 | 先 chmod 去只读 |
| send2trash 测试困难 | 测试中用 permanent 模式；send2trash 的测试用 mock |

---

## 8. 自检指南

1. 确认 `SyncResult` 5 个字段与第 3 节一致
2. 确认 `Syncer` 5 个方法签名一致
3. 确认原子写入流程：写 .镜合tmp → flush → fsync → os.replace
4. 确认 to_long_path 在所有路径操作前调用
5. 确认只读文件删除前去除只读属性
6. 确认 stop_flag 检查逻辑在 chunk 循环内
7. 确认异常不抛出（封装到 SyncResult.error）
8. 跑 `pytest tests/unit/test_syncer.py -v` 全绿
9. 文件行数检查
10. 更新 `docs/code-map.md`
11. 更新 `config/app.toml` 默认排除规则：追加 `"*.镜合tmp"`

---

## 9. 退回条件

以下情况执行者应退回：
- send2trash 在测试环境不可用（当前约定：安装到 .venv，测试中 recycle 相关用例可 mock）
- 对 .镜合tmp 是否应加入排除规则有疑问（当前已明确：必须加入）
- 对跨卷 os.replace 的行为有疑问（当前约定：步骤 2.4 不处理跨卷，留给 2.5）
- syncer.py 逼近 300 行限制（当前约定：part 1 控制在 200 行以内，给 part 2 留空间）
