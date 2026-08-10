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
