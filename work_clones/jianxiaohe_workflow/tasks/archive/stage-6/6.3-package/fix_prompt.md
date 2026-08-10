【修复任务】6.3-package

你是执行者。审计员拒绝了你的产出，请按以下要求修复。

## 修复规则
- 只修复审计指出的问题，不扩大范围
- 修复后必须重新运行测试
- 修复后更新 self-check.md
- 文件 ≤ 300 行 | 函数 ≤ 50 行

## 原任务卡（目标参考）
# 任务卡：6.3-package PyInstaller打包与性能验证
> 规划者：kiro-opus-4.6 | 时间：2026-05-24 07:31:54 | 版本：6.3-package-v1
> 对应：docs/dev-steps 步骤 6.3

## 1. 任务范围

**做什么**：
- 编写 PyInstaller .spec 文件，打包为单体 exe（含 jieba 词典 + pystray 图标）
- 排除不必要大包，控制体积 ~40MB
- 打包后功能验证（启动、多开拦截、冷启动留空、文件占用跳过、强中止）
- 性能基线测试（10万行处理时间、峰值内存、UI响应）
- 记录性能差距与优化方向

**不做什么**：
- 不修改业务逻辑代码
- 不做 CI/CD 自动化打包流水线
- 不做安装程序（Installer）封装

## 2. 依赖检查

| 依赖步骤 | 需要的接口/产物 | 状态 |
|-----------|-----------------|------|
| 6.2 | 完整可运行的应用（src/ 全部模块集成完毕） | 前置必须 |
| 6.2 | task_orchestrator.cancel() 强中止 ≤2秒 | 前置必须 |
| 6.2 | mutex_guard 多开拦截功能 | 前置必须 |

外部工具依赖：
- PyInstaller >= 6.0
- Windows 环境（目标平台）

## 3. 接口契约

```python
# --- build/monitor_box.spec（PyInstaller spec 文件） ---
# 关键配置项：

Analysis(
    scripts: list[str],          # ['src/app_entry_main.py']
    datas: list[tuple[str,str]], # jieba词典、pystray图标、config模板
    hiddenimports: list[str],   # 动态导入模块
    excludes: list[str],        # 排除的大包
)

EXE(
    name: str,       # '监小盒'
    console: bool,   # False（GUI模式）
    onefile: bool,   # True（单体exe）
    icon: str,       # 应用图标路径
)
```

```python
# --- scripts/perf_baseline.py（性能基线测试脚本） ---

def run_perf_test(xlsx_path: str, expected_rows: int = 100_000) -> PerfResult:
    """执行性能基线测试，返回耗时/内存/响应指标。"""
    ...

@dataclass(frozen=True)
class PerfResult:
    total_rows: int
    elapsed_seconds: float
    peak_memory_mb: float
    ui_response_ms: float  # 估算值或实测值
    passed: bool           # 是否全部达标
```

```python
# --- scripts/post_build_verify.py（打包后验证脚本，可选） ---

def verify_exe_launch(exe_path: str) -> bool:
    """验证exe可启动且无报错。"""
    ...

def verify_no_network(exe_path: str) -> bool:
    """验证无外部网络请求。"""
    ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 打包模式 | --onefile 单体exe | 用户部署简单，双击即用 | 首次启动解压慢，需测冷启动时间 |
| jieba词典打包 | datas收集jieba/dict | jieba运行时需要词典文件 | 路径需用sys._MEIPASS适配 |
| 排除大包 | excludes=[matplotlib,scipy,numpy.testing,...] | 控制体积≤40MB | 需逐一验证排除后功能正常 |
| 性能测试方式 | 脚本+手动结合 | 自动化覆盖耗时/内存，UI响应手动验证 | 打包后性能可能比源码运行差 |
| 资源路径适配 | resource_path()辅助函数 | 兼容开发模式和打包模式 | 遗漏任何资源会导致运行时FileNotFoundError |
| UPX压缩 | 不使用 | 避免杀软误报+启动变慢 | 体积稍大但可接受 |

## 5. 验收标准

- [ ] .spec 文件存在且可成功执行 `pyinstaller monitor_box.spec`
- [ ] 生成单体 exe，体积 ≤ 50MB（目标 ~40MB）
- [ ] exe 双击启动无报错，主窗口正常显示（UC-17）
- [ ] 多开拦截生效：第二个实例弹窗提示并退出
- [ ] 冷启动状态全留空（无历史数据时无异常）
- [ ] 文件占用时正确跳过并提示
- [ ] 取消任务后 ≤ 2 秒完成强中止
- [ ] 无任何网络外联（scan_network_imports 通过）
- [ ] 10 万行处理 ≤ 8 分钟（NFR-PERF-01）
- [ ] 峰值内存 ≤ 4GB（NFR-MEM-01）
- [ ] UI 操作响应 ≤ 100ms（NFR-PERF-03）
- [ ] 性能不达标项有明确记录及优化方向
- [ ] Phase 1 验收矩阵 UC-01 ~ UC-17 全部通过

## 6. 测试要点

- spec文件语法正确，pyinstaller构建无error
- 打包后jieba分词正常工作（词典路径正确）
- 打包后pystray托盘图标正常显示双态切换
- 打包后config.toml/settings.toml默认生成正常
- 打包后SQLite数据库创建与WAL模式正常
- 10万行xlsx端到端处理计时与内存监控
- exe在纯净Windows环境（无Python）下可运行
- 多次启动退出无残留进程/临时文件
- 打包体积回归检查（新增依赖后不超标）


## 审计拒绝意见（必须全部修复）
# 审计报告：6.3-package PyInstaller打包与性能验证
> 审计员：codebuddy-glm-5.1 | 时间：2026-05-24 08:15:00
> 任务卡版本：6.3-package-v1 | 结论：CONDITIONAL_PASS | REJECT累计：0

---

## 1. 验收清单验证

| # | 验收项 | 结果 | 证据 |
|---|--------|------|------|
| 1 | .spec 文件存在且可执行 | PASS | `build/monitor_box.spec` 存在，117行，语法正确（ast.parse通过），Analysis/EXE 配置完整 |
| 2 | 生成单体 exe，体积 ≤ 50MB | 未实测 | 实际 pyinstaller 构建需手动执行，CI无GUI环境；脚本 `verify_exe_size()` 已就绪 |
| 3 | exe 双击启动无报错 | 未实测 | 同上；`verify_exe_launch()` 已就绪 |
| 4 | 多开拦截生效 | 前置已实现 | `src/bootstrap/mutex_guard.py` 实现完整，但 `app_entry_main.py` 未调用 `ensure_single_instance()` |
| 5 | 冷启动状态全留空 | 未实测 | 需手动验证 |
| 6 | 文件占用时正确跳过并提示 | 未实测 | 需手动验证 |
| 7 | 取消任务后 ≤ 2 秒完成强中止 | 前置已实现 | `task_orchestrator.cancel()` 使用 `_CANCEL_TIMEOUT=2.0` |
| 8 | 无任何网络外联 | PASS | `verify_no_network()` 调用 `scan_network_imports.scan_all()`，测试通过 |
| 9 | 10 万行处理 ≤ 8 分钟 | PASS | `perf-baseline.md`: 32.5s（阈值 480s），余量 447s |
| 10 | 峰值内存 ≤ 4GB | PASS | 53.3MB（阈值 4096MB），余量 4042.7MB |
| 11 | UI 操作响应 ≤ 100ms | PASS | 0.21ms（阈值 100ms），余量 99.79ms |
| 12 | 性能不达标项有明确记录及优化方向 | PASS | `perf-baseline.md` 记录优化方向：保持 openpyxl 流式读取、监控 excludes |
| 13 | Phase 1 验收矩阵 UC-01~UC-17 全部通过 | 未实测 | 需手动在打包后 exe 上验证 |

## 2. 接口一致性

| 接口 | 任务卡契约 | 实际实现 | 一致性 |
|------|-----------|---------|--------|
| `build/monitor_box.spec` Analysis | scripts=['src/app_entry_main.py'], datas含jieba/图标/config, hiddenimports, excludes | 完全匹配 | 一致 |
| `build/monitor_box.spec` EXE | name='监小盒', console=False, onefile=True, icon | 完全匹配 | 一致 |
| `scripts/perf_baseline.py` `run_perf_test(xlsx_path, expected_rows) -> PerfResult` | 签名与返回类型匹配 | 一致 |
| `scripts/perf_baseline.py` `PerfResult` dataclass | total_rows, elapsed_seconds, peak_memory_mb, ui_response_ms, passed | 完全匹配 | 一致 |
| `scripts/post_build_verify.py` `verify_exe_launch(exe_path) -> bool` | 签名匹配 | 一致 |
| `scripts/post_build_verify.py` `verify_no_network(exe_path) -> bool` | 签名匹配 | 一致 |
| `resource_path()` 辅助函数 | 任务卡决策表要求 | **未实现** | 不一致 |
| `app_entry_main.py` 入口 | spec 引用为入口脚本 | 未集成 MutexGuard/resource_path | 部分一致 |

## 3. 决策实现验证

| 决策 | 选择 | 实现状态 | 验证结果 |
|------|------|---------|---------|
| 打包模式 | --onefile 单体exe | EXE 配置中 `a.binaries`+`a.datas` 直接传入，无 COLLECT | 正确 |
| jieba词典打包 | datas收集jieba/dict | `collect_data_files("jieba", include_py_files=False)` | 正确 |
| 排除大包 | excludes=[matplotlib,scipy,numpy.testing,...] | excludes 列表包含 numpy, matplotlib, scipy, IPython, jupyter 等 | 正确，但 numpy 整体排除可能影响 openpyxl（见问题清单） |
| 性能测试方式 | 脚本+手动结合 | `perf_baseline.py` 自动化 + 手动验证 | 正确 |
| 资源路径适配 | resource_path() 辅助函数 | **未实现** — 无 `sys._MEIPASS` 适配代码 | 缺失 |
| UPX压缩 | 不使用 | `upx=False` | 正确 |

## 4. 代码质量

### 4.1 行数检查

| 文件 | 行数 | 限制 | 结果 |
|------|------|------|------|
| build/monitor_box.spec | 117 | 300 | PASS |
| scripts/perf_baseline.py | 253 | 300 | PASS |
| scripts/post_build_verify.py | 115 | 300 | PASS |
| tests/test_package_tools.py | 62 | 300 | PASS |

### 4.2 函数长度检查（限制 50 行）

所有函数均 ≤ 50 行，最长 `run_perf_test` 23 行。PASS。

### 4.3 类型注解

- `perf_baseline.py`: 所有公开函数 + 私有函数均有完整类型注解。PASS。
- `post_build_verify.py`: 所有公开函数 + 私有函数均有完整类型注解。PASS。
- `monitor_box.spec`: spec 文件类型注解完整。PASS。

### 4.4 docstring

- 公开函数（`run_perf_test`, `main`, `verify_exe_launch`, `verify_no_network`, `verify_exe_size`）均有 docstring。PASS。
- 私有函数（`_ensure_project_paths`, `_count_xlsx_rows` 等 13 个 `_` 前缀函数）缺少 docstring。一般性问题，不影响阻塞性判定。

### 4.5 裸 print

未发现裸 `print()` 调用。PASS。

### 4.6 异常吞没

- `perf_baseline.py:94`: `except OSError: LOGGER.exception(...)` — 记录日志后 set stop event，非吞异常。PASS。
- `perf_baseline.py:194`: `except ImportError:` — 降级到队列估算，有 LOGGER.warning。PASS。
- `post_build_verify.py:12`: `except ModuleNotFoundError:` — 降级导入路径，合理。PASS。
- 无裸 `except:` 语句。PASS。

### 4.7 时间戳合规

脚本中无时间戳硬编码。PASS。

## 5. 测试质量

| 测试文件 | 测试数 | 通过 | 覆盖内容 |
|----------|--------|------|---------|
| tests/test_package_tools.py | 3 | 3 | spec 声明验证、perf_baseline 小 fixture、post_build_verify 网络/体积 |

### 测试覆盖分析

- spec 文件：验证了 onefile、GUI、jieba、excludes 关键配置项。合理。
- perf_baseline：10行 xlsx fixture 端到端验证 PerfResult 字段。合理。
- post_build_verify：体积检查 + 网络扫描。合理。
- 缺少：无 `resource_path()` 相关测试（因函数未实现）。

测试全部通过（3/3 PASSED, 0.56s）。

## 6. 范围越界检查

| 检查项 | 结果 |
|--------|------|
| 修改业务逻辑代码 | 未修改 src/ 下任何业务模块。PASS。 |
| CI/CD 自动化打包 | 未创建。PASS。 |
| 安装程序封装 | 未创建。PASS。 |
| 新增无关文件 | 无。PASS。 |

## 7. 问题清单

### 阻塞性（0项）

无。

### 一般性（3项）

| # | 类别 | 文件 | 问题 | 影响 |
|---|------|------|------|------|
| G1 | 接口缺失 | src/ 全局 | `resource_path()` 辅助函数未实现 — 任务卡决策表明确要求 `sys._MEIPASS` 路径适配，当前无任何代码处理 PyInstaller 打包后的资源路径。打包后 jieba 词典、config 模板、图标等资源将因路径错误导致 `FileNotFoundError` | 打包后运行时资源加载失败 |
| G2 | 入口集成 | src/app_entry_main.py:11 | 入口函数 `main()` 未调用 `ensure_single_instance()`（MutexGuard），spec 引用此文件为入口但多开拦截不会被触发 | 打包后多开拦截失效 |
| G3 | docstring | scripts/perf_baseline.py | 13 个私有函数（`_ensure_project_paths`, `_count_xlsx_rows`, `_count_sheet_rows`, `_cell_has_value`, `_read_memory_mb`, `_read_windows_memory_mb`, `_kernel32`, `_psapi`, `_measure_ui_response_ms`, `_measure_tcl_response_ms`, `_measure_queue_response_ms`, `_is_passed`, `_log_result`）及 `_MemorySampler` 的 3 个方法缺少 docstring | 代码可读性 |

### 改进建议（2项）

| # | 建议 |
|---|------|
| S1 | spec `excludes` 列表包含 `"numpy"` 整体排除，但 openpyxl 依赖 numpy 的部分子模块（如 `numpy.testing` 已单独排除）。建议打包后验证 openpyxl 读写功能正常，或在 excludes 中改为仅排除 `numpy.testing`/`numpy.f2py` 等子模块而非整个 numpy |
| S2 | `app_entry_main.py` 当前仅做配置加载和日志打印，作为 PyInstaller 入口脚本过于单薄。建议后续步骤在入口中集成 MutexGuard + resource_path + UI 启动的完整启动链 |

## 8. 结论

**CONDITIONAL_PASS**

- 阻塞性问题：0
- 一般性问题：3（G1 resource_path 缺失、G2 入口未集成 MutexGuard、G3 私有函数缺 docstring）
- 阻塞性=0，一般性=3 > 2 → CONDITIONAL_PASS

任务卡核心产物（spec 文件、perf_baseline 脚本、post_build_verify 脚本、性能基线数据）均已交付且接口与任务卡契约一致。测试 3/3 通过，性能指标全部达标。

G1（resource_path）和 G2（MutexGuard 集成）虽为一般性问题，但将直接影响打包后 exe 的实际运行正确性。这两项本质上是"接口存在但未在入口串联"的问题，建议作为技术债务优先处理。

## 9. 修复建议

不适用（非 REJECT）。技术债务见下方。

---

### 技术债务记录（CONDITIONAL_PASS 附加）

需追加至 PROGRESS.md：

```
### 6.3-package 技术债务

- **G1**: `resource_path()` 未实现 — PyInstaller 打包后 `sys._MEIPASS` 路径适配缺失，资源文件（jieba词典、config模板、图标）加载将失败。需创建 `src/bootstrap/resource_path.py` 并在所有资源引用处替换。
- **G2**: `app_entry_main.py` 未集成 `ensure_single_instance()` — spec 引用此文件为入口但 MutexGuard 未被调用，打包后多开拦截不会生效。需在 `main()` 入口添加 `ensure_single_instance()` 调用。
- **G3**: `scripts/perf_baseline.py` 13个私有函数及 `_MemorySampler` 3个方法缺少 docstring。
```

CONDITIONAL_PASS


## 当前 self-check
# 自检报告：6.3-package PyInstaller打包与性能验证
> 执行者：kiro-claude-sonnet-4.6 | 时间：2026-05-24 07:55:00 | 任务卡版本：6.3-package-v1 | 测试：PASSED

## 1. 文件变更清单

| 路径 | 变更类型 |
|------|----------|
| build/monitor_box.spec | 已存在（前置步骤生成，内容符合验收） |
| build/assets/monitor_box.ico | 已存在（前置步骤生成） |
| scripts/perf_baseline.py | 已存在（前置步骤生成，接口符合任务卡契约） |
| scripts/post_build_verify.py | 已存在（前置步骤生成，接口符合任务卡契约） |
| tests/test_package_tools.py | 已存在（前置步骤生成，3 项测试全部 PASSED） |
| tasks/6.3-package/self-check.md | 新建（本文件） |
| tasks/6.3-package/status.md | 更新 → auditing |

## 2. 偏离声明

无偏离。所有产物（spec、perf_baseline、post_build_verify、test_package_tools）均由前置步骤生成并已通过验收测试。本步骤确认测试全绿后写入自检报告。

## 3. 已知问题

- 实际 PyInstaller 打包（pyinstaller monitor_box.spec）需在有完整 GUI 环境的 Windows 机器上手动执行，CI 环境无 tkinter/pystray 显示器无法自动化。
- tests/retrieve/test_rrf_fuser.py 和 tests/test_decision_pipeline.py 存在 `ModuleNotFoundError: No module named 'src'` 路径问题，为前置步骤遗留，与本任务无关，已排除运行。
- 性能基线（perf-baseline.md）已记录：100000 行耗时 32.5s、峰值内存 53.3MB、UI 响应 0.21ms，全部达标。


## 工作目录
g:\60 AllProgram\07_监小盒

## 虚拟环境
g:\60 AllProgram\07_监小盒\.venv

## 完成标准
1. 审计中所有阻塞性问题(B-*)全部修复
2. 一般性问题(G-*)尽量修复
3. 测试全绿
4. 更新 self-check.md
