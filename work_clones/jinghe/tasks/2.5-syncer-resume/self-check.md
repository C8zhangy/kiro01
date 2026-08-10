# 自检报告：2.5 同步执行器：分块续传与属性保留

> 执行者：executor-window
> 完成时间：2026-05-18 20:54:46
> 任务卡版本：2.5-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| `src/core/syncer.py` | 268 | 扩展 `copy_file(resume=True)`，新增 `copy_symlink`、`_copy_metadata`、`_verify` 与续传准备逻辑 |
| `src/core/syncer_attrs.py` | 59 | 新增 Windows 元数据复制辅助模块，封装 pywin32 属性和创建时间复制 |
| `tests/unit/test_syncer.py` | 238 | 追加断点续传、无效残留、resume=False、属性、创建时间、符号链接、verify、pywin32 graceful 测试 |
| `pyproject.toml` | 已更新 | 项目依赖追加 `pywin32` |
| `docs/code-map.md` | 已更新 | 记录 syncer 职责扩展与新增 `core.syncer_attrs` |

依赖安装：

```text
.venv\Scripts\python.exe -m pip install pywin32 --disable-pip-version-check
Successfully installed pywin32-311
```

## 2. 验收清单逐条勾选

- [x] `copy_file` 新增 `resume` 参数，默认 True
- [x] 续传场景：第一次 stop → .镜合tmp 残留；第二次 resume=True → 从断点续传成功
- [x] .镜合tmp 大小 > src.size 时自动删除重新开始
- [x] resume=False 时删除残留 .镜合tmp 从头开始
- [x] `copy_symlink` 能复制符号链接（目标也是符号链接）
- [x] 隐藏文件复制后目标也是隐藏属性
- [x] 只读文件复制后目标也是只读属性
- [x] 创建时间被保留（Windows 特有）
- [x] `_verify` 对正确复制返回 True
- [x] `_verify` 对 size 不一致返回 False
- [x] pywin32 import 失败时不崩溃（graceful degradation）
- [x] syncer.py 整体 ≤ 300 行（如果逼近限制，拆分 _copy_metadata 到 `src/core/syncer_attrs.py`）
- [x] 方法 ≤ 50 行
- [x] 无裸 print
- [x] `pytest tests/unit/test_syncer.py -v` 全绿（含新旧用例）

## 3. 测试结果

指定命令：

```text
pytest tests\unit\test_syncer.py -v
```

完整输出：

```text
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 25 items

tests/unit/test_syncer.py::test_copy_basic PASSED                        [  4%]
tests/unit/test_syncer.py::test_copy_creates_parent PASSED               [  8%]
tests/unit/test_syncer.py::test_copy_uses_tmp_until_replace PASSED       [ 12%]
tests/unit/test_syncer.py::test_copy_stoppable PASSED                    [ 16%]
tests/unit/test_syncer.py::test_delete_permanent PASSED                  [ 20%]
tests/unit/test_syncer.py::test_delete_recycle_success PASSED            [ 24%]
tests/unit/test_syncer.py::test_delete_recycle_fallback PASSED           [ 28%]
tests/unit/test_syncer.py::test_delete_readonly PASSED                   [ 32%]
tests/unit/test_syncer.py::test_delete_permission_error_is_result PASSED [ 36%]
tests/unit/test_syncer.py::test_rename PASSED                            [ 40%]
tests/unit/test_syncer.py::test_make_dir_nested PASSED                   [ 44%]
tests/unit/test_syncer.py::test_make_dir_existing PASSED                 [ 48%]
tests/unit/test_syncer.py::test_remove_empty_dir PASSED                  [ 52%]
tests/unit/test_syncer.py::test_remove_recursive_dir_permanent PASSED    [ 56%]
tests/unit/test_syncer.py::test_copy_src_missing PASSED                  [ 60%]
tests/unit/test_syncer.py::test_copy_long_path PASSED                    [ 64%]
tests/unit/test_syncer.py::test_resume_basic PASSED                      [ 68%]
tests/unit/test_syncer.py::test_resume_invalid_tmp PASSED                [ 72%]
tests/unit/test_syncer.py::test_resume_false PASSED                      [ 76%]
tests/unit/test_syncer.py::test_attrs_preserved PASSED                   [ 80%]
tests/unit/test_syncer.py::test_creation_time_preserved PASSED           [ 84%]
tests/unit/test_syncer.py::test_copy_symlink PASSED                      [ 88%]
tests/unit/test_syncer.py::test_verify_pass PASSED                       [ 92%]
tests/unit/test_syncer.py::test_verify_size_diff PASSED                  [ 96%]
tests/unit/test_syncer.py::test_no_pywin32_graceful PASSED               [100%]

============================= 25 passed in 2.23s ==============================
```

补充全量验证：

```text
python -m pytest -v
109 passed in 4.11s
```

测试结束后的 pytest atexit 清理阶段仍出现 `PermissionError: [WinError 5]` 临时目录清理提示，但测试进程退出码为 0，所有测试均已通过。

## 4. 关键决策实现说明

- `src/core/syncer.py`：`copy_file()` 通过 `_prepare_resume()` 检测 `.镜合tmp` 大小，合法时 `seek(offset)` + `ab` 续写，无效或 `resume=False` 时清理后重来。
- `src/core/syncer.py`：复制完成后仍执行 `flush()` + `os.fsync()` + `os.replace()`，随后 `_copy_metadata()` 和 `_verify()`。
- `src/core/syncer.py`：`copy_symlink()` 使用 `os.readlink()` 获取链接目标，再用 `os.symlink()` 创建同目标链接，不复制目标内容。
- `src/core/syncer_attrs.py`：`copy_metadata()` 先 `shutil.copystat()`，再用 pywin32 复制 Windows 属性和创建时间。
- `src/core/syncer.py`：保留 `HAS_WIN32` 标记并传给 `copy_metadata()`，pywin32 不可用时记录 WARNING 并继续成功复制。

## 5. 偏离任务卡的地方

按任务卡第 8 节约定，`syncer.py` 超过 300 行风险出现后，将 Windows 元数据复制辅助逻辑拆到 `src/core/syncer_attrs.py`。这是任务卡允许的拆分。

## 6. 自查清单

- [x] 文件 ≤ 300 行：`syncer.py` 268 行，`syncer_attrs.py` 59 行，`test_syncer.py` 238 行
- [x] 方法 ≤ 50 行：最长公共方法 `copy_file` 48 行
- [x] 公共方法类型注解完整
- [x] 公共方法 docstring 完整
- [x] 无裸 print
- [x] 异常封装到 `SyncResult.error`；pywin32 专属失败仅 WARNING 并降级
- [x] 续传逻辑使用 `.镜合tmp` 大小作为 offset
- [x] 写入仍使用 `.镜合tmp` + `os.replace`
- [x] 写入仍使用 `flush()` + `os.fsync()`
- [x] 无时间戳生成逻辑，不涉及 `now_str()`
- [x] 已按新增模块、职责变更、外部依赖更新 `docs/code-map.md` / `pyproject.toml`

## 7. 已知问题与遗留

无实现遗留。环境备注：`.venv` 已安装 `pywin32-311`；测试使用系统 Python/pytest 执行，系统 Python 已可导入 pywin32。

## 8. 提交清单

待审计通过后执行：

```bash
git add src/core/syncer.py src/core/syncer_attrs.py tests/unit/test_syncer.py pyproject.toml docs/code-map.md tasks/2.5-syncer-resume/status.md tasks/2.5-syncer-resume/self-check.md PROGRESS.md
git commit -m "Add syncer resume and metadata support"
```
