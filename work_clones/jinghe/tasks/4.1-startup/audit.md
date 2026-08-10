# 审计报告：4.1 开机自启（注册表）

> 审计员：auditor-window
> 审计时间：2026-05-19 21:14:44
> 任务卡版本：4.1-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | `src/startup.py` 存在，包含 5 个公共函数 + 1 个常量 | 读源码计数：6 个公共函数（is_enabled/enable/disable/get_current_exe_path/is_frozen/is_path_outdated）+ 2 个常量（APP_NAME/REG_PATH）。接口契约第 3 节定义 6 个函数，实现与契约一致。`?planner`：验收标准写"5 个"与接口契约的"6 个"不一致 | ✅ 按接口契约判定通过 |
| 2 | `is_enabled()` 未设置时返回 False | 代码 L30: `except FileNotFoundError: return False`；测试 test_is_enabled_returns_false_when_value_missing 验证 | ✅ |
| 3 | `enable()` 写入后注册表值为 `"<path>" --silent` | 代码 L54: `command = f'"{path}" --silent'`；测试 test_enable_writes_quoted_silent_command 验证 | ✅ |
| 4 | `enable()` 写入的路径两端有双引号 | 代码 L54: `f'"{path}" --silent'`，路径被 `"` 包围；测试断言 `startswith('"')` 且 `'" --silent' in` | ✅ |
| 5 | `disable()` 后 `is_enabled()` 返回 False | 测试 test_disable_deletes_existing_value 验证 | ✅ |
| 6 | `disable()` 项不存在时返回 False 不报错 | 代码 L89-90: `except FileNotFoundError: return False`；测试 test_disable_returns_false_when_value_missing | ✅ |
| 7 | `is_path_outdated()` 路径一致返回 False | 测试 test_is_path_outdated_returns_false_for_same_path | ✅ |
| 8 | `is_path_outdated()` 路径不一致返回 True | 测试 test_is_path_outdated_returns_true_for_different_path | ✅ |
| 9 | `is_path_outdated()` 未设置自启时返回 False | 代码 L126-127: `except FileNotFoundError: return False`；测试 test_is_path_outdated_returns_false_when_value_missing | ✅ |
| 10 | `is_frozen()` 开发模式返回 False | 代码 L111: `return bool(getattr(sys, "frozen", False))`；测试 test_is_frozen_returns_false_in_development_mode | ✅ |
| 11 | `enable()` 开发模式返回 False 不写注册表 | 代码 L49-51: `if not is_frozen(): return False`；测试 test_enable_returns_false_in_development_mode 断言 `values == {}` 且 `opened_keys == []` | ✅ |
| 12 | `get_current_exe_path()` 返回 Path 类型且为绝对路径 | 代码 L102: `return Path(sys.executable).resolve()`；测试 test_get_current_exe_path_returns_absolute_path | ✅ |
| 13 | 所有函数有类型注解 + docstring | 逐函数检查：6 个公共函数均有 `-> 返回类型` 和 docstring（含 Args/Returns/Raises） | ✅ |
| 14 | 所有 winreg.OpenKey 用 with 语句 | 搜索源码：L27, L56, L81, L124 共 4 处 OpenKey 均用 with | ✅ |
| 15 | 异常处理：OSError 记日志后 raise，FileNotFoundError 作正常分支 | is_enabled L30-34, enable L63-65, disable L89-93, is_path_outdated L126-130 均符合 | ✅ |
| 16 | 无裸 print，日志走 `get_app_logger` | 源码中无 print 调用，L14: `logger = get_app_logger(__name__)` | ✅ |
| 17 | 文件 ≤ 300 行，函数 ≤ 50 行 | 文件 152 行；最长函数 enable() 32 行 | ✅ |
| 18 | pytest tests/unit/test_startup.py -v 全绿 | 独立运行 pytest：11 passed in 0.75s | ✅ |

## 2. 接口契约一致性

| 函数 | 任务卡签名 | 实现签名 | 一致 |
|------|-----------|---------|------|
| `is_enabled()` | `() -> bool` | `() -> bool` | ✅ |
| `enable()` | `(exe_path: Path \| None = None) -> bool` | `(exe_path: Path \| None = None) -> bool` | ✅ |
| `disable()` | `() -> bool` | `() -> bool` | ✅ |
| `get_current_exe_path()` | `() -> Path` | `() -> Path` | ✅ |
| `is_frozen()` | `() -> bool` | `() -> bool` | ✅ |
| `is_path_outdated()` | `() -> bool` | `() -> bool` | ✅ |
| `APP_NAME` | `str = "镜合"` | `str = "镜合"` | ✅ |
| `REG_PATH` | `str = r"Software\..."` | `str = r"Software\..."` | ✅ |

## 3. 关键决策实现验证

| 决策 | 选择 | 实现验证 | 一致 |
|------|------|---------|------|
| 注册表路径 | HKCU | 全部使用 `winreg.HKEY_CURRENT_USER` | ✅ |
| 值格式 | `"exe_path" --silent` | L54: `f'"{path}" --silent'` | ✅ |
| 开发模式保护 | is_frozen() False → enable 返回 False | L49-51: `if not is_frozen(): return False` | ✅ |
| 注册表句柄 | with 语句自动关闭 | 4 处 OpenKey 均用 with | ✅ |
| 路径检测 | `getattr(sys, 'frozen', False)` | L111: `return bool(getattr(sys, "frozen", False))` | ✅ |
| 异常处理 | catch OSError 记日志 raise | 所有 OSError 用 `logger.exception` + `raise` | ✅ |

## 4. 代码质量

| 检查项 | 结果 |
|--------|------|
| 文件行数 | 152 行 ✅ (≤300) |
| 最长函数 | enable() 32 行 ✅ (≤50) |
| 公共函数类型注解 | 6/6 ✅ |
| 公共函数 docstring | 6/6 ✅ |
| 裸 print | 0 ✅ |
| 吞异常 | 0 ✅ |
| winreg OpenKey 未 with | 0 ✅ |
| 时间戳格式 | N/A（本模块无时间戳生成） |

## 5. 测试质量

| 指标 | 值 |
|------|-----|
| 测试用例数 | 11 |
| pytest 结果 | 11 passed |
| 任务卡测试要点覆盖 | 13/13 全覆盖 |
| FakeRegistry 覆盖 | OpenKey/QueryValueEx/SetValueEx/DeleteValue + assert_all_closed 验证资源释放 |

测试要点逐项覆盖：

| 测试要点 | 对应测试函数 |
|---------|------------|
| is_enabled: 无项 → False | test_is_enabled_returns_false_when_value_missing |
| is_enabled: 有项 → True | test_is_enabled_returns_true_when_value_exists |
| enable: frozen=True → True | test_enable_writes_quoted_silent_command |
| enable: frozen=False → False | test_enable_returns_false_in_development_mode |
| enable: 指定 exe_path | test_enable_writes_quoted_silent_command |
| enable: 路径含空格 → 双引号 | test_enable_writes_quoted_silent_command（"Program Files"） |
| enable: 路径含中文 → 正常写入 | test_enable_writes_quoted_silent_command（"镜合 App.exe"） |
| disable: 有项 → True | test_disable_deletes_existing_value |
| disable: 无项 → False | test_disable_returns_false_when_value_missing |
| is_path_outdated: 一致 → False | test_is_path_outdated_returns_false_for_same_path |
| is_path_outdated: 不一致 → True | test_is_path_outdated_returns_true_for_different_path |
| is_path_outdated: 未设 → False | test_is_path_outdated_returns_false_when_value_missing |
| get_current_exe_path: 绝对 Path | test_get_current_exe_path_returns_absolute_path |

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| self-check 声明变更 | src/startup.py（新增）、tests/unit/test_startup.py（新增） |
| 实际新增文件 | 与声明一致 |
| 已跟踪文件修改 | 无（PROGRESS.md/docs/pyproject.toml 的修改为其他角色/历史遗留，非本步骤引入） |
| 未声明变更 | 无 |

## 7. 偏离与问题清单

### 阻塞性

无。

### 一般性

无。

### 改进建议

1. **?planner**：任务卡验收标准第 1 条写"5 个公共函数 + 1 个常量"，但接口契约（第 3 节）定义了 6 个公共函数和 2 个常量。建议统一措辞，避免后续审计歧义。

## 8. 审计结论

**PASS**

- 阻塞性问题：0
- 一般性问题：0
- 改进建议：1（?planner 任务卡措辞）

实现质量优秀：接口签名与任务卡完全一致、6 项设计决策全部正确落地、编码规范无违规、测试全覆盖、无范围越界。

## 9. 给执行者的具体修复建议

无（PASS，无需返工）。
