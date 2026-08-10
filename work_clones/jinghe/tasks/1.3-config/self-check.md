# 自检报告：1.3 配置管理模块

> 执行者：executor-window
> 完成时间：2026-05-18 19:15:34
> 任务卡版本：1.3-v1

## 1. 实现产物

| 文件 | 行数 | 说明 |
|------|------|------|
| src/config.py | 174 | TOML 配置管理器与默认配置 |
| tests/unit/test_config.py | 101 | 配置管理单元测试 |
| pyproject.toml | 12 | 新增 `tomli_w` 运行依赖 |
| docs/code-map.md | 33 | 同步记录新增模块职责 |
| tasks/1.3-config/status.md | 7 | 执行状态记录 |

## 2. 验收清单逐条勾选

- [x] `src/config.py` 存在，包含 `Config` 类（5 个公共方法）+ `get_default_config()` 函数
- [x] 所有公共方法和函数有类型注解 + docstring
- [x] 配置文件不存在时，`load()` 自动创建默认配置文件并加载成功
- [x] `config.get('sync.mode')` 返回 `"auto"`（默认值）
- [x] `config.get('sync.nonexist', 'fallback')` 返回 `'fallback'`
- [x] `config.set('sync.mode', 'manual')` 后重新 `load()` 仍得到 `'manual'`
- [x] `on_change` 注册的回调在 `set` 时被调用，参数为新值
- [x] 回调中再次 `set` 同一 key 不死循环
- [x] 配置文件损坏（非法 TOML）时，`load()` 不抛异常，备份原文件为 .bak，重置为默认
- [x] `save()` 使用原子写入（.tmp + os.replace）
- [x] `.tmp` 残留不影响下次 `load()`
- [x] `get_default_config()` 返回的字典包含 sync/paths/delete/logging/exclude 五个顶级 key
- [x] 文件 ≤ 300 行，函数/方法 ≤ 50 行
- [x] 无裸 print
- [x] `tests/unit/test_config.py` 存在且 `pytest tests/unit/test_config.py -v` 全绿

## 3. 测试结果

依赖安装：

```text
cmd: python -m venv .venv
exit code: 0

cmd: .venv/Scripts/pip install tomli_w
result: tomli_w 1.2.0 installed in .venv
```

指定验证命令：

```text
cmd: pytest tests/unit/test_config.py -v
exit code: 0
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0 -- C:\Users\Administrator\Miniconda3\python.exe
cachedir: .pytest_cache
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
plugins: anyio-4.12.1
collecting ... collected 10 items

tests/unit/test_config.py::test_default_creation PASSED                  [ 10%]
tests/unit/test_config.py::test_dot_path_get_set PASSED                  [ 20%]
tests/unit/test_config.py::test_get_missing_key PASSED                   [ 30%]
tests/unit/test_config.py::test_listener_called PASSED                   [ 40%]
tests/unit/test_config.py::test_listener_no_recursion PASSED             [ 50%]
tests/unit/test_config.py::test_atomic_write_no_corruption PASSED        [ 60%]
tests/unit/test_config.py::test_corrupt_recovery PASSED                  [ 70%]
tests/unit/test_config.py::test_tmp_residue_ignored PASSED               [ 80%]
tests/unit/test_config.py::test_default_config_top_level_keys PASSED     [ 90%]
tests/unit/test_config.py::test_saved_toml_can_be_read PASSED            [100%]

============================= 10 passed in 0.44s ==============================
```

全量测试：

```text
cmd: pytest
exit code: 0
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-9.0.2, pluggy-1.5.0
rootdir: G:\60 AllProgram\02 program
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.12.1
collected 31 items

tests\unit\test_config.py ..........                                     [ 32%]
tests\unit\test_paths.py ...........                                     [ 67%]
tests\unit\test_timestamp.py ..........                                  [100%]

============================= 31 passed in 1.74s ==============================
```

说明：pytest 返回码为 0；当前机器的全局 pytest 在退出清理系统临时目录时仍会输出被忽略的 `PermissionError` atexit 噪声，测试结果不受影响。

## 4. 关键决策实现说明

- `get_default_config()` 内嵌默认配置，结构对齐 `config/app.toml`，包含 sync/paths/delete/logging/exclude 五个顶级 key。
- `Config.load()` 在文件不存在时写入默认配置；遇到非法 TOML 时用 `os.replace` 备份为 `.bak`，记录 `logging.error`，再恢复默认配置。
- `Config.save()` 使用 `app.toml.tmp` 临时文件加 `os.replace` 原子替换。
- `Config.get()` 和 `Config.set()` 支持点号路径；`set()` 会创建缺失的中间字典并立即持久化。
- 监听器按 key 注册，`_notifying` 集合防止回调中再次 `set` 同一 key 造成死循环。
- `tomli_w` 安装在 `.venv`，并记录在 `pyproject.toml` 依赖中；本地开发环境若未激活 `.venv`，`src/config.py` 会尝试从项目 `.venv/Lib/site-packages` 载入。

## 5. 偏离任务卡的地方

无。

## 6. 自查清单

- [x] 文件均小于 300 行
- [x] 函数/方法均小于 50 行
- [x] 公共函数和公共方法均有类型注解和 docstring
- [x] 无裸 `print`
- [x] `save()` 写入失败时不吞异常，`OSError` 自然上抛
- [x] 损坏恢复路径使用 `logging.error`
- [x] 原子写入使用 `.tmp + os.replace`
- [x] 本步骤未直接调用 `datetime.now().strftime()`
- [x] 文档时间戳精确到秒
- [x] 已更新 `docs/code-map.md`

## 7. 已知问题与遗留

- `.venv` 中已安装 `tomli_w`，但未安装 pytest；当前验证使用全局 pytest。普通 `pytest` 命令已可通过。
- 当前机器 pytest 退出时有系统临时目录清理权限噪声，返回码为 0。

## 8. 提交清单

待审计通过后执行：

```powershell
git add src/config.py tests/unit/test_config.py pyproject.toml docs/code-map.md tasks/1.3-config/status.md tasks/1.3-config/self-check.md PROGRESS.md
git commit -m "feat: add config manager"
```
