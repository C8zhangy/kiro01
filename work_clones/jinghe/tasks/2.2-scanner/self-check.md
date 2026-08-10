# 自检报告：2.2 文件元数据与扫描器

> 执行者：executor-window
> 完成时间：2026-05-18 20:03:25
> 任务卡版本：2.2-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| `src/core/comparator.py` | 155 | 新增 `FileMetadata` 与 `FolderScanner`，支持栈式扫描、排除过滤、权限容错、符号链接识别 |
| `tests/unit/test_scanner.py` | 203 | 新增扫描器单元测试，覆盖任务卡验收用例与边界 |
| `docs/code-map.md` | 已更新 | 记录新增 `core.comparator` 模块职责 |

## 2. 验收清单逐条勾选

- [x] `src/core/comparator.py` 存在，包含 `FileMetadata`（dataclass）和 `FolderScanner`（2 个公共方法）
- [x] `FileMetadata` 使用 `frozen=True, slots=True`
- [x] 所有公共方法有类型注解 + docstring
- [x] 扫描含 100 文件 + 10 子目录的目录，结果数量 = 100 + 10
- [x] 排除模式生效：被排除的文件不在结果中
- [x] 目录本身出现在结果中（is_dir=True）
- [x] rel_path 使用 `/` 分隔符
- [x] 隐藏文件被扫描到（attributes 含隐藏位）
- [x] 符号链接被识别（is_symlink=True），不追踪目标
- [x] 权限不足的子目录跳过、不中断扫描
- [x] root 不存在时抛 FileNotFoundError
- [x] scan_iter 产出的结果与 scan 一致
- [x] 文件 ≤ 300 行，方法 ≤ 50 行
- [x] 无裸 print
- [x] `tests/unit/test_scanner.py` 存在且 `pytest tests/unit/test_scanner.py -v` 全绿

## 3. 测试结果

指定命令：

```text
pytest tests\unit\test_scanner.py -v
```

完整输出：

```text
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 12 items

tests/unit/test_scanner.py::test_scan_basic PASSED                       [  8%]
tests/unit/test_scanner.py::test_scan_100_files_and_10_directories PASSED [ 16%]
tests/unit/test_scanner.py::test_scan_excluded PASSED                    [ 25%]
tests/unit/test_scanner.py::test_scan_posix_separator PASSED             [ 33%]
tests/unit/test_scanner.py::test_scan_root_not_found PASSED              [ 41%]
tests/unit/test_scanner.py::test_scan_iter_matches_scan PASSED           [ 50%]
tests/unit/test_scanner.py::test_scan_metadata_values PASSED             [ 58%]
tests/unit/test_scanner.py::test_scan_directory_excluded PASSED          [ 66%]
tests/unit/test_scanner.py::test_file_metadata_is_frozen_and_slotted PASSED [ 75%]
tests/unit/test_scanner.py::test_hidden_file_attributes_scanned PASSED   [ 83%]
tests/unit/test_scanner.py::test_symlink_is_identified_and_not_followed PASSED [ 91%]
tests/unit/test_scanner.py::test_permission_error_is_skipped PASSED      [100%]

============================= 12 passed in 1.49s ==============================
```

补充全量验证：

```text
python -m pytest -v
72 passed in 2.71s
```

全量测试结束后的 pytest atexit 清理阶段出现 `PermissionError: [WinError 5]` 临时目录清理提示，但测试进程退出码为 0，所有测试均已通过。

## 4. 关键决策实现说明

- `src/core/comparator.py`：`FileMetadata` 使用 `@dataclass(frozen=True, slots=True)`，字段与任务卡契约一致。
- `src/core/comparator.py`：`FolderScanner.scan_iter()` 使用 `list` 栈模拟深度优先扫描，不使用函数递归。
- `src/core/comparator.py`：`_iter_entries()` 使用 `with os.scandir(...)` 确保目录句柄释放，权限和扫描错误记录 WARNING 后跳过。
- `src/core/comparator.py`：`_metadata_for_entry()` 使用 `entry.stat(follow_symlinks=False)` 读取元数据，目录 size 归 0，rel_path 用 `as_posix()`。
- `src/core/comparator.py`：目录入结果后再决定是否入栈；符号链接不被当作目录下钻。
- `src/core/comparator.py`：用 `(st_dev, st_ino)` 集合做目录访问标记；没有 inode 时跳过循环检测。

## 5. 偏离任务卡的地方

无。

## 6. 自查清单

- [x] 文件 ≤ 300 行：`comparator.py` 155 行
- [x] 方法 ≤ 50 行：最长公共方法 `scan_iter` 31 行
- [x] 公共方法类型注解完整
- [x] 公共方法 docstring 完整
- [x] 无裸 print
- [x] 未吞异常：权限和 stat 错误按任务卡约定记录 WARNING 后跳过；root 不存在抛 FileNotFoundError
- [x] 无文件写入逻辑，不涉及原子写入
- [x] 无时间戳生成逻辑，不涉及 `now_str()`
- [x] 已按新增模块要求更新 `docs/code-map.md`

## 7. 已知问题与遗留

无实现遗留。环境备注：`.venv\Scripts\python.exe -m pytest` 在上一步已确认缺少 pytest，本次继续使用系统 Python/pytest 验证。

## 8. 提交清单

待审计通过后执行：

```bash
git add src/core/comparator.py tests/unit/test_scanner.py docs/code-map.md tasks/2.2-scanner/status.md tasks/2.2-scanner/self-check.md PROGRESS.md
git commit -m "Implement folder scanner"
```
