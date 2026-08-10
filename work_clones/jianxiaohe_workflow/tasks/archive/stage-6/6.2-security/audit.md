# 审计报告：6.2-security 零出网扫描与安全加固
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 07:35:00
> 任务卡版本：6.2-security-v1 | 结论：PASS | REJECT累计：0

## 1. 验收清单验证

| # | 验收标准 | 结果 | 证据 |
|---|---------|------|------|
| 1 | `scan_network_imports` 能检出全部禁用模式 | PASS | 测试 `test_network_scan_detects_banned_import_patterns` 覆盖 `import socket`、`from requests import get`、`from urllib.request import urlopen`、`__import__("requests")`、`import http.client as http_client`、`from ftplib import FTP`，6项全部检出 |
| 2 | 对正常代码不误报 | PASS | 测试 `test_network_scan_ignores_plain_strings` 验证字符串含"socket requests urllib"不误报 |
| 3 | `scan_hardcoded_terms` 检出硬编码分类词 | PASS | 测试 `test_hardcoded_terms_scan_detects_source_literals` 检出源码中 `label = "工资"` |
| 4 | config.toml / settings.toml 不误报 | PASS | 测试 `test_hardcoded_terms_scan_excludes_tests_and_config` 验证 tests/、config.toml、settings.toml 中的同类词均不报 |
| 5 | `scan_bare_print` 检出裸print | PASS | 测试 `test_bare_print_scan_detects_print_only`：`print("debug")` 检出，`logger.info(...)` 不报 |
| 6 | `run_all_checks` 失败时 exit code=1 | PASS | 测试 `test_security_check_returns_one_when_any_scan_fails` 验证返回1；`test_security_check_returns_zero_for_clean_source` 验证通过返回0 |
| 7 | Excel读取异常有中文提示 | PASS | 测试 `test_excel_invalid_file_exception_has_chinese_error` 验证 `ExcelFormatError("无法读取 .xlsx 文件")` |
| 8 | SQLite损坏抛 DatabaseCorruptionError + 日志 | PASS | 测试 `test_sqlite_integrity_failure_raises_and_logs` 验证异常抛出且日志含 "SQLite integrity_check 失败" |
| 9 | 磁盘空间不足抛 InsufficientDiskSpaceError | PASS | 测试 `test_disk_space_low_raises_insufficient_space` 验证异常 match="磁盘空间不足" |
| 10 | 文件被占用时有明确提示 | PASS | 测试 `test_file_occupied_error_code_has_chinese_warning` 验证返回 True 且日志含 "文件被占用" |
| 11 | 收支并存处理逻辑正确 | PASS | 测试 `test_income_and_expense_coexist_uses_net_amount` 验证 `_net_amount("100.50", "40.25") == 60.25` |
| 12 | 所有时间戳精确到秒 | PASS | 测试 `test_timestamp_formats_include_seconds` 验证 `LOG_DATE_FORMAT`、`dedup_engine._TS_FMT`、`repo_task_history._TS_FMT`、`_task_history_helpers._TS_FMT` 均为 `"%Y-%m-%d %H:%M:%S"` |
| 13 | src/ 无裸 print 残留 | PASS | 测试 `test_current_src_has_no_bare_print` 通过；手动运行 `scan_bare_print(Path("src"))` 返回空 dict |

## 2. 接口一致性

| 接口 | 任务卡签名 | 实际签名 | 一致 |
|------|-----------|---------|------|
| `scan_file_for_network` | `(filepath: Path) -> list[str]` | `(filepath: Path) -> list[str]` | YES |
| `scan_all` | `(src_dir: Path) -> dict[str, list[str]]` | `(src_dir: Path) -> dict[str, list[str]]` | YES |
| `BANNED_MODULES` | `set[str]` 含5项 | `set[str]` = `{"socket","requests","urllib","http.client","ftplib"}` | YES |
| `scan_hardcoded_terms` | `(src_dir: Path, terms_file: Path\|None=None) -> dict[str, list[str]]` | 完全一致 | YES |
| `scan_bare_print` | `(src_dir: Path) -> dict[str, list[str]]` | `(src_dir: Path) -> dict[str, list[str]]` | YES |
| `run_all_checks` | `(src_dir: Path) -> int` | `(src_dir: Path) -> int` | YES |

额外导出：`_EXTRA_BANNED_MODULES`（含 `"httplib"`）和 `_ALL_BANNED_MODULES`，这是对旧版 Python 2 `httplib` 的兼容，属于合理扩展，不违反契约。

## 3. 决策实现验证

| 决策 | 要求 | 实现 | 符合 |
|------|------|------|------|
| 网络检测方式 | AST Import/Attribute 分析 | `_NetworkVisitor` 继承 `ast.NodeVisitor`，处理 `visit_Import`、`visit_ImportFrom`、`visit_Call`（含 `__import__`/`importlib.import_module` 动态导入） | YES |
| 硬编码词检测 | 正则+白名单排除 | `_TermVisitor` + `re.compile`；排除 `_EXCLUDED_DIRS`（tests等）和 `_EXCLUDED_FILENAMES`（config.toml等）；排除 docstring | YES |
| 扫描集成点 | exit code 非零 | `run_all_checks` 返回 `1 if any(checks.values()) else 0`；`__main__` 用 `raise SystemExit(main())` | YES |
| 错误处理巡检 | 人工审查+checklist确认 | 测试覆盖全部4类异常（Excel/SQLite/磁盘/文件占用）+ 收支并存 + 时间戳格式 | YES |

## 4. 代码质量

### 4.1 一票否决项检查

| 检查项 | 结果 |
|--------|------|
| 文件>300行 | 全部 <130行，PASS |
| 函数>50行 | 最长函数 `_sample_row`(sample_intake_mapper.py:35行) 非本次新增；新增文件中无>50行函数，PASS |
| 缺类型注解/docstring | 所有公开函数均有类型注解和 docstring，PASS |
| 裸 print | scripts/ 目录扫描无裸 print，PASS |
| 吞异常 | 无 `except: pass` 或 `except Exception: pass` 模式，PASS |
| 时间戳违规 | 所有 `_TS_FMT` / `LOG_DATE_FORMAT` 均为 `%Y-%m-%d %H:%M:%S`，PASS |

### 4.2 代码风格

- 使用 `from __future__ import annotations` 统一类型注解风格
- AST 解析带 `type_comments=True`
- SyntaxError 均优雅降级返回违规描述，不崩溃
- `security_check.py` 的 try/except import 回退兼容包内和命令行两种运行方式

## 5. 测试质量

| 指标 | 结果 |
|------|------|
| 测试总数 | 14 |
| 通过率 | 100% (14/14) |
| 网络扫描正向 | 覆盖 import/from/from...import/`__import__`/别名导入/ftplib |
| 网络扫描反向 | 覆盖字符串中含关键词不误报 |
| 硬编码词正向 | 源码字符串字面量中的业务词检出 |
| 硬编码词反向 | tests/、config.toml、settings.toml 排除 |
| 裸 print 正向 | `print("debug")` 检出 |
| 裸 print 反向 | `logger.info(...)` 不误报 |
| 聚合入口 | 失败返回1、通过返回0 |
| 错误处理 | Excel/SQLite/磁盘/文件占用 各1测试 |
| 收支并存 | `_net_amount` 正向计算验证 |
| 时间戳 | 4处 `_TS_FMT` 格式断言 |
| 真实 src/ | `test_current_src_has_no_bare_print` 对实际代码库扫描 |

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 修改业务逻辑代码 | NO — 仅 `sqlite_schema.py` 增加1行 error 日志，无逻辑变更 |
| 新增运行时功能模块 | NO — scripts/ 为开发时工具，不入运行时依赖 |
| 修改 task-card | NO |

`src/bootstrap/sqlite_schema.py` 变更说明：仅新增 `import logging`、`_LOGGER = logging.getLogger(__name__)`、`_LOGGER.error("SQLite integrity_check 失败：%s", joined)` 一行。这是验收标准 #8（"日志记录"）的必要实现，属合理范围。

## 7. 问题清单

### 阻塞性

无。

### 一般性

1. **scan_hardcoded_terms 排除范围仅按目录名/文件名**：`_EXCLUDED_DIRS` 用硬编码目录名集合（`"tests"`, `"__pycache__"` 等），若项目新增非 src 子目录含合法业务词（如 `docs/`），需手动加入排除列表。当前对项目结构而言足够。

2. **security_check.py 的 import 回退使用 bare except ModuleNotFoundError**：try/except 回退模式虽可工作，但隐式依赖导入顺序。在正常 `python -m scripts.security_check` 执行时走 try 分支；直接 `python scripts/security_check.py` 走 except 分支。功能正确但稍显隐晦。

### 改进建议

1. `scan_hardcoded_terms.py` 的 `DEFAULT_TERMS` 可考虑未来外部化为配置文件，当前硬编码词表已满足任务需求。
2. `_iter_python_files` 在三个脚本中重复定义，可抽取为公共工具函数。但各脚本设计为独立可运行，当前重复可接受。

## 8. 结论

**PASS**

- 阻塞性问题：0
- 一般性问题：2（≤2）
- 全部13项验收标准通过
- 接口签名与任务卡完全一致
- 4项关键设计决策正确实现
- 14项测试全部通过
- 无范围越界
- 无一票否决项

## 9. 修复建议

不适用（PASS 无需返工）。
