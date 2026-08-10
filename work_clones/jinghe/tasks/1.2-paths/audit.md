# 审计报告：1.2 路径工具与数据目录初始化

> 审计员：auditor-window
> 审计时间：2026-05-18 18:46:25
> 任务卡版本：1.2-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | `src/utils/paths.py` 存在，包含 6 个公共函数 + 3 个常量 | 读源码确认：to_long_path, get_app_data_dir, get_config_path, get_log_dir, get_state_path, normalize_path = 6 函数；APP_NAME, LONG_PATH_PREFIX, UNC_LONG_PREFIX = 3 常量 | ✅ PASS |
| 2 | 所有公共函数有类型注解 + docstring | 逐函数检查：6/6 均有参数类型、返回类型、docstring | ✅ PASS |
| 3 | `to_long_path('C:\\foo')` 返回 `'\\\\?\\C:\\foo'` | test_long_path_basic 通过 + 11/11 测试全绿 | ✅ PASS |
| 4 | `to_long_path('\\\\server\\share\\file')` 返回 `'\\\\?\\UNC\\server\\share\\file'` | test_long_path_unc 通过 | ✅ PASS |
| 5 | `to_long_path` 对已带 `\\?\` 前缀的路径不重复添加 | test_long_path_idempotent 通过 | ✅ PASS |
| 6 | `to_long_path('')` 抛 `ValueError` | 独立运行 `to_long_path('')` → `ValueError: 路径不能为空` | ✅ PASS |
| 7 | `to_long_path` 对相对路径先转绝对再加前缀 | test_long_path_relative 通过；源码第31行 `os.path.abspath` 确认 | ✅ PASS |
| 8 | `get_app_data_dir()` 返回的目录实际存在 | test_app_data_dir_created 通过 | ✅ PASS |
| 9 | `get_log_dir()` 返回的目录实际存在 | test_log_dir_created 通过 | ✅ PASS |
| 10 | `get_config_path()` 返回路径以 `config/app.toml` 结尾，且 config/ 目录存在 | test_config_path 通过；断言 `path.parts[-2:] == ("config", "app.toml")` 且 `path.parent.exists()` | ✅ PASS |
| 11 | `get_state_path()` 返回路径以 `sync_state.json` 结尾 | test_state_path 通过；断言 `path.name == "sync_state.json"` | ✅ PASS |
| 12 | `normalize_path` 能去掉 `\\?\` 前缀并返回绝对路径 | test_normalize_strips_prefix 通过；独立验证 `normalize_path(r'\\?\C:\foo\bar')` → `C:\foo\bar`，is_absolute=True | ✅ PASS |
| 13 | `tests/unit/test_paths.py` 存在且 pytest 全绿 | 独立运行 `pytest tests/unit/test_paths.py -v` → 11 passed | ✅ PASS |
| 14 | 文件 ≤ 300 行 | paths.py 94 行，test_paths.py 92 行 | ✅ PASS |

**结论**：14/14 全部通过。

---

## 2. 接口契约一致性

| 任务卡接口 | 源码实现 | 一致性 |
|-----------|---------|--------|
| `to_long_path(p: str \| Path) -> str` | 第13行签名完全一致 | ✅ |
| `get_app_data_dir() -> Path` | 第37行签名完全一致 | ✅ |
| `get_config_path() -> Path` | 第49行签名完全一致 | ✅ |
| `get_log_dir() -> Path` | 第60行签名完全一致 | ✅ |
| `get_state_path() -> Path` | 第71行签名完全一致 | ✅ |
| `normalize_path(p: str \| Path) -> Path` | 第80行签名完全一致 | ✅ |
| `APP_NAME: str = "镜合"` | 第8行完全一致 | ✅ |
| `LONG_PATH_PREFIX: str = "\\\\?\\"` | 第9行完全一致 | ✅ |
| `UNC_LONG_PREFIX: str = "\\\\?\\UNC\\"` | 第10行完全一致 | ✅ |
| `to_long_path('')` 抛 `ValueError("路径不能为空")` | 第27行完全一致 | ✅ |
| 目录创建失败让 `OSError` 自然上抛 | `mkdir(parents=True, exist_ok=True)` 无 try/except | ✅ |

---

## 3. 关键决策实现验证

| 决策 | 任务卡要求 | 实际实现 | 验证结果 |
|------|-----------|---------|---------|
| `to_long_path` 用字符串操作 | 返回 str，不走 pathlib | 使用 `os.fspath` + `os.path.abspath` + 字符串拼接 | ✅ |
| `get_app_data_dir` 回退策略 | environ → Path.home() | 第43行 `os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")` | ✅ |
| 路径中用硬编码中文"镜合" | `APP_NAME` 常量 | 第8行 `APP_NAME = "镜合"`，第44行 `base_dir / APP_NAME` | ✅ |
| `normalize_path` 去掉 `\\?\` 前缀 | 内部存储统一用标准形式 | 第90-93行处理 UNC_LONG_PREFIX 和 LONG_PATH_PREFIX | ✅ |
| `to_long_path` 对相对路径先转绝对 | `os.path.abspath` 后再加前缀 | 第31行 `os.path.abspath(path_text)` | ✅ |

---

## 4. 代码质量

| 检查项 | 文件 | 结果 |
|--------|------|------|
| 文件行数 ≤ 300 | paths.py: 94行, test_paths.py: 92行 | ✅ |
| 函数行数 ≤ 50 | to_long_path: 22行, get_app_data_dir: 10行, get_config_path: 9行, get_log_dir: 9行, get_state_path: 7行, normalize_path: 15行 | ✅ |
| 公共函数有类型注解 | 6/6 均有参数类型和返回类型 | ✅ |
| 公共函数有 docstring | 6/6 均有 | ✅ |
| 无裸 print | Select-String 搜索无匹配 | ✅ |
| 无吞异常 | Select-String 搜索无匹配；`mkdir` 无 try/except 包裹 | ✅ |
| 时间戳格式 | self-check: `2026-05-18 18:28:03` | ✅ 精确到秒 |
| docs/code-map.md 同步更新 | 新增 `utils.paths` 模块条目 | ✅ |

---

## 5. 测试质量

- 用例数：11 个
- 覆盖范围：
  - 常量验证：1 个（test_constants）
  - to_long_path：5 个（basic, unc, idempotent, empty_raises, relative）
  - 目录创建函数：4 个（app_data_dir, log_dir, config_path, state_path）
  - normalize_path：1 个（strips_prefix）
- 使用 `monkeypatch` + `tmp_path` 避免污染真实 %APPDATA% ✅
- `test_config_path` 额外验证 `not path.exists()`（文件本身不应创建）✅
- `test_state_path` 同样验证 `not path.exists()` ✅
- 独立运行 pytest：11 passed ✅

---

## 6. 范围越界检查

**self-check 第1节声明的变更文件**：4 个

**实际未跟踪文件（与步骤 1.2 相关）**：

| 文件 | 声明 | 实际 | 判定 |
|------|------|------|------|
| src/utils/paths.py | ✅ | ✅ | 合规 |
| tests/unit/test_paths.py | ✅ | ✅ | 合规 |
| docs/code-map.md | ✅ | ✅ | 合规 |
| tasks/1.2-paths/status.md | ✅ | ✅ | 合规 |
| tasks/1.2-paths/self-check.md | ❌ 未声明 | 存在 | 流程性产物，轻微遗漏 |
| tasks/1.2-paths/task-card.md | — | 存在（规划者产出） | 无需声明 |
| .kiro/steering/planner-role.md | — | 存在（非本步骤产出） | 无需声明 |

**已修改文件**：PROGRESS.md（全局进度文件，合理）、docs/ 下 4 个指令文件（步骤 1.1 之前的修改，非执行者本步骤变更）。

**结论**：无越界修改。

---

## 7. 偏离与问题清单

### 阻塞性

无。

### 一般性

无。

### 改进建议

| # | 问题 | 建议 |
|---|------|------|
| 1 | self-check.md 第1节"实现产物"遗漏了自身文件 | 执行者在未来步骤中应将 self-check.md 也纳入实现产物列表 |

---

## 8. 审计结论

**PASS**

- 阻塞性问题：0
- 一般性问题：0
- 改进建议：1（self-check.md 自声明遗漏，同步骤 1.1）

全部 14 条验收标准独立验证通过，接口契约完全一致，关键决策实现正确，编码规范无违规，测试全绿且覆盖充分，无范围越界。

---

## 9. 给执行者的具体修复建议

无阻塞性问题，无需修复。改进建议：后续步骤在 self-check.md 第1节"实现产物"中包含自身文件。
