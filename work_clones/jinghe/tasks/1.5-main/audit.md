# 审计报告：1.5 入口骨架（最小可启动）

> 审计员：auditor-window
> 审计时间：2026-05-18 19:41:38
> 任务卡版本：1.5-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | `src/main.py` 存在，包含 `parse_args`, `init_app`, `shutdown`, `main` 四个函数 + `APP_VERSION` 常量 | 读源码，确认四个函数和常量均存在 | ✅ PASS |
| 2 | `src/__main__.py` 存在，使 `python -m src` 能启动 | 读源码，确认 import main + sys.exit(main()) | ✅ PASS |
| 3 | 所有公共函数有类型注解 + docstring | 逐函数检查签名和 docstring | ✅ PASS |
| 4 | `python -m src` 能启动，打印启动日志后正常退出（退出码 0） | test_main_normal_exit + 执行者手动验证 | ✅ PASS |
| 5 | `python -m src --silent` 不输出到控制台，但 app.log 有启动记录 | test_main_silent 覆盖 | ✅ PASS |
| 6 | 启动后 `%APPDATA%\镜合\config\app.toml` 存在 | test_init_app_creates_resources 验证 config_path.exists() | ✅ PASS |
| 7 | 启动后 `%APPDATA%\镜合\logs\app.log` 有启动日志 | test_startup_log_contains_version_and_time 验证 | ✅ PASS |
| 8 | app.log 中包含 `镜合 启动 v0.1.0` 和启动时间 | 测试断言 `镜合 启动 v{APP_VERSION}` + 正则匹配时间格式 | ✅ PASS |
| 9 | 手动在 main 中 raise RuntimeError 后，crash.log 包含完整 traceback | test_crash_log_written 覆盖，monkeypatch init_app 为 raise | ✅ PASS |
| 10 | crash.log 中时间戳格式正确（YYYY-MM-DD HH:MM:SS） | 测试正则 `\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}` | ✅ PASS |
| 11 | Ctrl+C 触发优雅退出，app.log 有退出记录 | test_sigint_handler_exits_zero + test_shutdown_saves_and_logs_exit | ✅ PASS |
| 12 | 文件 ≤ 300 行，函数 ≤ 50 行 | main.py 109 行，__main__.py 10 行，各函数均 ≤ 50 行 | ✅ PASS |
| 13 | 无裸 print | grep 源码，无 print 调用 | ✅ PASS |
| 14 | `tests/unit/test_main.py` 存在且 pytest 全绿 | 独立运行 `pytest tests/unit/test_main.py -v` → 10 passed | ✅ PASS |

---

## 2. 接口契约一致性

| 函数/常量 | 任务卡签名 | 实际签名 | 一致？ |
|-----------|-----------|---------|--------|
| `parse_args` | `(argv: list[str] \| None = None) -> Namespace` | `(argv: list[str] \| None = None) -> Namespace` | ✅ |
| `init_app` | `(args: Namespace) -> Config` | `(args: Namespace) -> Config` | ✅ |
| `shutdown` | `(config: Config) -> None` | `(config: Config) -> None` | ✅ |
| `main` | `(argv: list[str] \| None = None) -> int` | `(argv: list[str] \| None = None) -> int` | ✅ |
| `APP_VERSION` | `str = "0.1.0"` | `str = "0.1.0"` | ✅ |
| `__main__.py` | `from src.main import main` + `sys.exit(main())` | 一致 | ✅ |

所有接口签名与任务卡完全一致。

---

## 3. 关键决策实现验证

| 决策 | 任务卡选择 | 实际实现 | 验证结果 |
|------|-----------|---------|---------|
| 启动顺序固定 | 路径 → 日志 → 配置 | `init_app`: get_app_data_dir() → setup_logging() → Config.load() | ✅ 一致 |
| --silent 控制控制台 | silent=INFO 无控制台；非 silent=DEBUG 有控制台 | level = "INFO" if args.silent else "DEBUG" | ✅ 一致 |
| crash.log 独立写入 | 直接 open 追加写，不走 logging | `_write_crash_log()` 使用 `crash_path.open("a")` | ✅ 一致 |
| 信号处理 | signal(SIGINT, handler) 里 sys.exit(0) | `_handle_sigint` 调用 `sys.exit(0)` | ✅ 一致 |
| 当前阶段直接退出 | main 返回 0 | 初始化完成后 `return 0` | ✅ 一致 |
| crash.log fallback | — | `_safe_crash_log_dir()` 在 OSError 时 fallback 到 `Path("logs")` | ✅ 合理扩展 |

---

## 4. 代码质量

| 文件 | 行数 | 最长函数(行) | 类型注解 | docstring | 裸 print | 吞异常 |
|------|------|-------------|---------|-----------|---------|--------|
| src/main.py | 109 | main() ~11行 | ✅ 全覆盖 | ✅ 全覆盖 | ❌ 无 | ❌ 无 |
| src/__main__.py | 10 | — | ✅ | ✅ | ❌ 无 | ❌ 无 |
| tests/unit/test_main.py | 121 | — | 部分 | — | ❌ 无 | ❌ 无 |

**函数长度明细**（src/main.py）：
- `parse_args`: 7 行（L30-36）
- `init_app`: 8 行（L48-55）
- `shutdown`: 4 行（L64-66）
- `main`: 10 行（L78-88）
- `_handle_sigint`: 2 行（L91-92）
- `_write_crash_log`: 5 行（L96-101）
- `_safe_crash_log_dir`: 3 行（L104-108）

所有函数均远小于 50 行限制。

**异常处理检查**：
- `main()` 中 `except SystemExit: raise` — 正确，不吞退出
- `main()` 中 `except Exception` → 写 crash.log + return 1 — 正确，有处理
- `_safe_crash_log_dir()` 中 `except OSError` → fallback — 正确，有降级处理

---

## 5. 测试质量

- 用例数：10
- 覆盖范围：
  - 参数解析（默认值、silent）：2 用例
  - 资源创建（目录、配置文件）：1 用例
  - 主入口正常退出：1 用例
  - silent 模式无控制台输出：1 用例
  - 退出钩子和信号注册：1 用例
  - 启动日志内容验证：1 用例
  - shutdown 保存和退出日志：1 用例
  - crash.log 写入：1 用例
  - SIGINT 处理器退出码：1 用例
- 独立运行结果：**10 passed in 0.43s** ✅

测试使用 `monkeypatch` 替换路径函数，避免写入真实 `%APPDATA%`，设计合理。

---

## 6. 范围越界检查

| 变更文件 | 是否任务卡声明 | 说明 |
|---------|--------------|------|
| src/main.py | ✅ | 任务卡核心产出 |
| src/__main__.py | ✅ | 任务卡核心产出 |
| tests/unit/test_main.py | ✅ | 任务卡核心产出 |
| docs/code-map.md | ✅ | 任务卡第8节第9条要求 |
| tasks/1.5-main/ | ✅ | 工作目录 |
| PROGRESS.md | ✅ | 流程要求 |
| docs/auditor-instructions.md | ⚠️ | 速查卡流程优化，非本步骤变更 |
| docs/executor-instructions.md | ⚠️ | 速查卡流程优化，非本步骤变更 |
| docs/planner-instructions.md | ⚠️ | 速查卡流程优化，非本步骤变更 |

docs 下三个速查卡的修改是 START_HERE.md 重构后同步更新的遗留变更，内容为增加前置说明和调整步骤编号，属于流程文档优化，不影响本步骤功能。

---

## 7. 偏离与问题清单

### 阻塞性问题

无。

### 一般性问题

1. **docstring 详细度不足**：`init_app` 和 `shutdown` 的 docstring 只写了 Args/Returns，未包含任务卡第3节中描述的详细执行步骤（如 init_app 的"按固定顺序执行：1.确保数据目录 2.初始化日志 3.加载配置 4.记录启动日志"）。当前 docstring 功能性描述够用，但不如任务卡清晰。

2. **流程文档遗留变更混入**：`docs/auditor-instructions.md`、`docs/executor-instructions.md`、`docs/planner-instructions.md` 三个文件有未提交的修改，属于之前步骤的速查卡优化，与步骤 1.5 功能无关。建议在 commit 时注意区分，或单独提交。

### 改进建议

1. `__main__.py` 中 `from __future__ import annotations` 在当前用法下非必要（仅用于类型注解延迟求值，该文件无类型注解），移除可减少不必要的导入。

---

## 8. 审计结论

**PASS** — 阻塞性问题 0，一般性问题 2（≤ 2 阈值）。

所有验收标准均通过独立验证，接口签名与任务卡一致，关键决策正确实现，代码质量合格，测试覆盖充分，无范围越界。

---

## 9. 给执行者的具体修复建议

无需修复。一般性问题为建议性质，不阻塞合并。
