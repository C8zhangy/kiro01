# 任务卡：2.5 同步执行器：分块续传与属性保留

> 规划者：planner-window
> 创建时间：2026-05-18 20:38:42
> 任务卡版本：2.5-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.5

---

## 1. 任务范围

**做什么**：
- 扩展 `src/core/syncer.py`，在已有 `copy_file` 上增加断点续传、属性保留、符号链接复制能力
- 扩展 `tests/unit/test_syncer.py`，追加新用例
- 需要引入第三方依赖 `pywin32`（Windows 属性/时间操作）

**不做什么**：
- 不修改 `SyncResult` 数据结构（步骤 2.4 已定义）
- 不实现同步管理器的调度逻辑（步骤 2.9 的事）
- 不做跨卷复制的特殊处理（本项目假定同机场景）

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 2.4 | `src/core/syncer.py` part 1 | `Syncer`, `SyncResult`, `TMP_SUFFIX`, `copy_file`, `make_dir` |

**新增第三方依赖**：
- `pywin32`：Windows API 访问（SetFileAttributes, SetFileTime）
- 安装命令：`.venv/Scripts/pip install pywin32`

---

## 3. 接口契约

**文件**：`src/core/syncer.py`（扩展已有类）

新增/修改的方法：

```python
class Syncer:
    # 修改已有方法签名（追加 resume 参数）
    def copy_file(
        self,
        src: Path,
        dst: Path,
        stop_flag: Optional[Event] = None,
        resume: bool = True,
    ) -> SyncResult:
        """复制单个文件（支持断点续传）。

        resume=True 时的行为：
        1. 检测 dst.镜合tmp 是否存在
        2. 存在 → 读取其大小作为 start_offset
        3. start_offset > src.size → .镜合tmp 无效，删除重来
        4. start_offset <= src.size → seek 到 offset，append 模式写入
        5. 写完后 flush + fsync + os.replace

        resume=False 时：删除残留 .镜合tmp 后从头开始。

        Args:
            src: 源文件绝对路径
            dst: 目标文件绝对路径
            stop_flag: 可选停止信号
            resume: 是否启用断点续传（默认 True）

        Returns:
            SyncResult（offset 字段记录中断位置）
        """

    def copy_symlink(self, src: Path, dst: Path) -> SyncResult:
        """复制符号链接。

        读取 src 的链接目标，在 dst 创建相同的符号链接。
        不复制链接目标的内容。

        Args:
            src: 源符号链接路径
            dst: 目标路径

        Returns:
            SyncResult

        注意：
        - 需要管理员权限或开发者模式
        - 权限不足时 result.success=False, result.error=OSError
        """

    def _copy_metadata(self, src: Path, dst: Path) -> None:
        """复制文件元数据（属性+时间）。

        三步：
        1. shutil.copystat(src, dst)：mtime + atime + 权限模式
        2. win32api.SetFileAttributes：隐藏/只读/系统/归档位
        3. win32file.SetFileTime：创建时间（Windows 特有）

        Args:
            src: 源文件路径（读取属性）
            dst: 目标文件路径（设置属性）

        注意：内部方法，异常由调用方处理。
        pywin32 不可用时 graceful degradation（记 WARNING，跳过属性设置）。
        """

    def _verify(self, src: Path, dst: Path) -> bool:
        """快速校验复制结果。

        比较：size 一致 + mtime 差 ≤ 2 秒。
        不做哈希校验（性能考虑）。

        Args:
            src: 源文件
            dst: 目标文件

        Returns:
            True 表示校验通过
        """
```

**copy_file 完整流程（含续传）**：
```
1. to_long_path 转换 src/dst
2. 确保 dst 父目录存在
3. tmp_path = dst + TMP_SUFFIX
4. if resume and tmp_path.exists():
     offset = tmp_path.stat().st_size
     if offset > src.stat().st_size:
       delete tmp_path, offset = 0
   else:
     offset = 0, delete tmp_path if exists
5. open src seek(offset), open tmp_path 'ab' or 'wb'
6. chunk loop:
     read chunk → write → check stop_flag
7. if stopped: return SyncResult(partial=True, offset=current)
8. flush + fsync
9. os.replace(tmp_path, dst)
10. _copy_metadata(src, dst)
11. _verify(src, dst)
12. return SyncResult(success=True, bytes_copied=total)
```

**异常约定**：
- 与步骤 2.4 一致：所有异常封装到 SyncResult.error
- `_copy_metadata` 中 pywin32 失败：记 WARNING，不视为整体失败
- `copy_symlink` 权限不足：result.success=False

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 续传用 .镜合tmp 文件大小做 offset | 简单可靠 | 不需要额外状态文件；tmp 文件就是进度记录 |
| offset > src.size 视为无效 | 删除重来 | 可能是旧版本残留或源文件缩小了 |
| 属性保留用 pywin32 | Windows API 最完整 | shutil.copystat 不能保留创建时间和隐藏/系统属性 |
| pywin32 不可用时 graceful degradation | 记 WARNING 继续 | 非核心功能，不阻塞同步 |
| _verify 只做 size+mtime | 不做 hash | hash 大文件太慢，快速校验足够捕获绝大部分问题 |
| resume 默认 True | 大文件友好 | 用户无需关心；小文件 offset=0 等于从头来 |

---

## 5. 验收标准

- [ ] `copy_file` 新增 `resume` 参数，默认 True
- [ ] 续传场景：第一次 stop → .镜合tmp 残留；第二次 resume=True → 从断点续传成功
- [ ] .镜合tmp 大小 > src.size 时自动删除重新开始
- [ ] resume=False 时删除残留 .镜合tmp 从头开始
- [ ] `copy_symlink` 能复制符号链接（目标也是符号链接）
- [ ] 隐藏文件复制后目标也是隐藏属性
- [ ] 只读文件复制后目标也是只读属性
- [ ] 创建时间被保留（Windows 特有）
- [ ] `_verify` 对正确复制返回 True
- [ ] `_verify` 对 size 不一致返回 False
- [ ] pywin32 import 失败时不崩溃（graceful degradation）
- [ ] syncer.py 整体 ≤ 300 行（如果逼近限制，拆分 _copy_metadata 到 `src/core/syncer_attrs.py`）
- [ ] 方法 ≤ 50 行
- [ ] 无裸 print
- [ ] `pytest tests/unit/test_syncer.py -v` 全绿（含新旧用例）

---

## 6. 验证用例

**用例 1：断点续传完整流程**
```python
def test_resume_basic(tmp_path):
    src = tmp_path / "big.bin"
    src.write_bytes(b"x" * (10 * 1024 * 1024))  # 10MB

    stop = Event()
    # 用小 chunk 确保能中断
    syncer = Syncer(chunk_size=1024 * 1024)  # 1MB chunk
    import threading
    threading.Timer(0.01, stop.set).start()
    r1 = syncer.copy_file(src, tmp_path / "dst.bin", stop_flag=stop)
    assert r1.partial
    assert (tmp_path / "dst.bin.镜合tmp").exists()
    tmp_size = (tmp_path / "dst.bin.镜合tmp").stat().st_size
    assert 0 < tmp_size < 10 * 1024 * 1024

    # 续传
    r2 = syncer.copy_file(src, tmp_path / "dst.bin", resume=True)
    assert r2.success
    assert (tmp_path / "dst.bin").read_bytes() == src.read_bytes()
    assert not (tmp_path / "dst.bin.镜合tmp").exists()
```

**用例 2：无效残留自动清理**
```python
def test_resume_invalid_tmp(tmp_path):
    src = tmp_path / "small.txt"
    src.write_text("hello")  # 5 bytes
    # 制造一个比源文件大的 .镜合tmp
    tmp_file = tmp_path / "dst.txt.镜合tmp"
    tmp_file.write_bytes(b"x" * 100)

    r = Syncer().copy_file(src, tmp_path / "dst.txt", resume=True)
    assert r.success
    assert (tmp_path / "dst.txt").read_text() == "hello"
```

**用例 3：resume=False 忽略残留**
```python
def test_resume_false(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("hello")
    tmp_file = tmp_path / "b.txt.镜合tmp"
    tmp_file.write_bytes(b"partial")

    r = Syncer().copy_file(src, tmp_path / "b.txt", resume=False)
    assert r.success
    assert (tmp_path / "b.txt").read_text() == "hello"
    assert not tmp_file.exists()
```

**用例 4：属性保留（需 pywin32）**
```python
def test_attrs_preserved(tmp_path):
    pytest.importorskip("win32api")
    import win32api, win32con
    src = tmp_path / "hidden.txt"
    src.write_text("x")
    win32api.SetFileAttributes(str(src), win32con.FILE_ATTRIBUTE_HIDDEN)

    r = Syncer().copy_file(src, tmp_path / "dst.txt")
    assert r.success
    attrs = win32api.GetFileAttributes(str(tmp_path / "dst.txt"))
    assert attrs & win32con.FILE_ATTRIBUTE_HIDDEN
```

**用例 5：符号链接复制**
```python
def test_copy_symlink(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("content")
    link = tmp_path / "link"
    os.symlink(target, link)

    r = Syncer().copy_symlink(link, tmp_path / "dst_link")
    assert r.success
    assert (tmp_path / "dst_link").is_symlink()
    assert os.readlink(tmp_path / "dst_link") == str(target)
```

**用例 6：_verify 通过**
```python
def test_verify_pass(tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("hello")
    dst = tmp_path / "b.txt"
    Syncer().copy_file(src, dst)
    assert Syncer()._verify(src, dst)
```

**用例 7：pywin32 不可用时 graceful**
```python
def test_no_pywin32_graceful(tmp_path, monkeypatch):
    # mock pywin32 导入失败
    monkeypatch.setattr("src.core.syncer.HAS_WIN32", False)
    src = tmp_path / "a.txt"
    src.write_text("hello")
    r = Syncer().copy_file(src, tmp_path / "b.txt")
    assert r.success  # 仍然成功，只是没有属性保留
```

运行命令：`pytest tests/unit/test_syncer.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| pywin32 安装可能失败（CI 环境） | HAS_WIN32 标记 + graceful degradation |
| 符号链接需要管理员权限 | 权限不足返回 error，不崩溃 |
| SetFileTime 需要文件句柄 | 复制完属性设置在 os.replace 之后 |
| syncer.py 可能超 300 行 | _copy_metadata 逻辑较多时拆到 syncer_attrs.py |
| 续传后文件内容不一致（src 中间被修改） | _verify 最后校验 size |

---

## 8. 自检指南

1. 确认 `copy_file` 新增了 `resume` 参数
2. 确认续传逻辑：检测 .镜合tmp → offset → seek → append
3. 确认无效残留清理逻辑
4. 确认 `_copy_metadata` 三步：copystat → SetFileAttributes → SetFileTime
5. 确认 HAS_WIN32 标记和 graceful degradation
6. 确认 `copy_symlink` 实现
7. 确认 `_verify` 快速校验逻辑
8. syncer.py 总行数 ≤ 300（如超，拆出 syncer_attrs.py）
9. 跑 `pytest tests/unit/test_syncer.py -v` 全绿
10. 更新 `docs/code-map.md`

---

## 9. 退回条件

以下情况执行者应退回：
- pywin32 安装后仍无法 import win32api（当前约定：用 HAS_WIN32 标记做 graceful degradation）
- syncer.py 超 300 行且不清楚如何拆分（当前约定：_copy_metadata 及相关逻辑拆到 `src/core/syncer_attrs.py`）
- 对续传时 src 被修改的 edge case 处理有疑问（当前约定：_verify 检查 size，不一致则 result.success=False 要求重来）
- 对符号链接权限问题的测试环境有困难（当前约定：用 pytest.importorskip 或 skip 标记）
