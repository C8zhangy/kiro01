# 任务卡：2.10 端到端集成验证（CLI）

> 规划者：planner-window
> 创建时间：2026-05-19 00:28:15
> 任务卡版本：2.10-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.10

## 1. 任务范围

做：实现 `tests/integration/cli_smoke.py` 烟雾测试脚本，可独立 `python tests/integration/cli_smoke.py` 运行；覆盖阶段二所有典型场景。
不做：不引入新源代码模块；不做 pytest 集成（独立脚本）；不做 CI 配置；不做 100MB 大文件测试入仓（用 `.gitignore` 排除）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 1.3 | `Config(path).load()` |
| 2.8 | `SyncState(path).load()` |
| 2.9 | `SyncManager(config, state).start()/add_pair()/shutdown()` |
| 1.4 | `setup_logging(level, log_dir)`（用于打印调试日志） |

## 3. 接口契约

```python
"""tests/integration/cli_smoke.py

CLI 烟雾测试：不依赖 pytest，独立可运行。
用法：python tests/integration/cli_smoke.py
退出码：0 全通过；1 有失败。
"""

from pathlib import Path


# ---- 辅助函数 ----

def setup_test_env() -> tuple[Path, Path, Path]:
    """创建临时 A、B 目录和 state 目录。

    Returns: (folder_a, folder_b, work_dir)
    """


def teardown_test_env(work_dir: Path) -> None:
    """清理临时目录。"""


def wait_until(predicate, timeout: float = 10.0, interval: float = 0.3) -> bool:
    """轮询等待断言成立。

    Returns: True 表示在 timeout 内成立；False 超时。
    """


def run_case(name: str, func) -> bool:
    """执行单个测试用例并打印结果。

    Returns: True 通过，False 失败。
    """


# ---- 用例（每个返回 True/False）----

def case_create_file(a: Path, b: Path) -> bool: ...
def case_modify_file(a: Path, b: Path) -> bool: ...
def case_delete_file(a: Path, b: Path) -> bool: ...
def case_rename_file(a: Path, b: Path) -> bool: ...
def case_nested_dir(a: Path, b: Path) -> bool: ...
def case_file_in_nested(a: Path, b: Path) -> bool: ...
def case_delete_nested_dir(a: Path, b: Path) -> bool: ...
def case_hidden_file(a: Path, b: Path) -> bool: ...
def case_large_file(a: Path, b: Path) -> bool: ...        # 100MB
def case_chinese_filename(a: Path, b: Path) -> bool: ...
def case_long_path(a: Path, b: Path) -> bool: ...
def case_conflict_timestamp(a: Path, b: Path) -> bool: ...
def case_resume_after_interrupt(a: Path, b: Path) -> bool: ...
def case_excluded_pattern(a: Path, b: Path) -> bool: ...


def main() -> int:
    """主入口。

    Returns: 退出码（0 全通过 / 1 有失败）
    """


if __name__ == "__main__":
    import sys
    sys.exit(main())
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 不用 pytest | 独立可执行脚本 | dev-steps 明确要求，验收标准是 CLI 跑通 | 不能用 pytest fixture，需自己写 setup/teardown |
| 临时目录 | `tempfile.mkdtemp()` 在系统 temp 下创建 | 不污染项目目录 | 用例执行后必须清理，用 try/finally 包裹 main |
| 配置文件路径 | 用 `tempfile.mkdtemp` 下的 `cfg.toml` 和 `state.json` | 隔离 %APPDATA% 真实数据 | 不要直接读写真实 %APPDATA% |
| sleep 等待 | 用 `wait_until(predicate, timeout)` 轮询 | 比 fixed sleep 快且更鲁棒 | 大文件用例 timeout 要给足（30s+） |
| 大文件大小 | 100MB（dev-steps 规定） | 验证分块续传 | 临时目录磁盘空间够用；测试结束立即清理 |
| 失败时的处理 | 打印异常 + traceback，继续跑后续用例 | 收集所有失败而不是首个失败就退出 | 用 try/except 包裹每个用例 |
| 输出格式 | `[i/N] 用例名 ... PASS/FAIL` 一行式 | dev-steps 已规定 | 失败时下一行打印异常信息 |
| 中断恢复用例 | 启动 mgr → 写 100MB 文件 → mgr.shutdown(timeout=0.1) → 启动新 mgr → recover() → 验证完整 | 不真实 SIGINT（跨平台麻烦） | 验证 .镜合tmp 在中断后存在，恢复后被替换 |
| 冲突用例 | 先两边都写同一文件不同内容 → start mgr → 等同步 → 验证两边内容相同（按 mtime 较新者） | timestamp 策略默认行为 | 写文件后强制 `os.utime` 设定 mtime 差距 > 2 秒 |
| 排除用例 | A 端创建 `*.tmp` → 等 5 秒 → B 端不存在该文件 | exclude.patterns 默认含 *.tmp | 默认配置由 Config 提供 |

## 5. 验收标准

- [ ] `tests/integration/cli_smoke.py` 存在，包含 14 个测试用例函数 + main + 4 个辅助函数
- [ ] 所有公共函数有类型注解 + docstring（极简）
- [ ] `python tests/integration/cli_smoke.py` 可独立执行（不需要 pytest）
- [ ] 主流程：setup → 启动 mgr → 跑 14 用例 → shutdown → teardown
- [ ] 每个用例独立打印 `[i/14] 名称 ... PASS/FAIL`
- [ ] 末尾打印总计：`总计：N 通过，M 失败`
- [ ] 全部通过时进程退出码 0；任一失败退出码 1
- [ ] 不污染 %APPDATA% 真实目录（用临时 cfg/state 路径）
- [ ] 大文件用例临时文件不入 git（在 `.gitignore` 中追加 `tests/integration/_smoke_tmp/` 或类似规则）
- [ ] 用例失败时打印 traceback，但不中断后续用例
- [ ] try/finally 兜底确保无论成败都 teardown
- [ ] 文件 ≤ 300 行（如逼近，可拆 `cli_smoke_cases.py` 存所有 case_* 函数）
- [ ] 函数 ≤ 50 行
- [ ] 无裸 print 仅指业务代码——本脚本是测试输出，**允许**用 print 打印用例结果（属于报告输出，非业务日志）

## 6. 测试要点

本步骤本身就是测试脚本，不需要再写测试。验收靠手动执行：

- 全新环境跑 → 14 个用例全 PASS，退出码 0
- 临时目录在脚本结束后已清理（无残留）
- shutdown 后没有残留 Python 子线程

每个用例的核心断言：

- create：A 写 hello.txt → wait_until B 出现 hello.txt 且内容相同
- modify：A 改 hello.txt 内容 → wait_until B 内容也变
- delete：A 删 hello.txt → wait_until B 也消失
- rename：A 把 x.txt 改名 y.txt → wait_until B 端 y.txt 出现且 x.txt 消失
- nested_dir：A mkdir sub/deep → wait_until B 端目录树相同
- file_in_nested：A 在 sub/deep 写 a.txt → wait_until B 同位置出现
- delete_nested_dir：A 删整个 sub → wait_until B 端 sub 消失
- hidden：A 创建并设隐藏属性 → wait_until B 端出现且属性匹配
- large：A 写 100MB 文件 → wait_until(timeout=60) B 端文件大小相同
- chinese：A 写 "中文文件.txt" → wait_until B 端文件名一致
- long_path：A 创建超过 260 字符路径文件 → wait_until B 同位置出现
- conflict：双方写不同内容 → start mgr → wait_until 两边内容一致（按 mtime）
- resume：写 100MB 中 mgr.shutdown(timeout=0.1) → 新建 mgr → recover() → wait_until 完整
- excluded：A 写 .tmp 文件 → 等 5 秒 → 断言 B 端不存在

注意：
- 每个用例开始前清理 A、B 残留（避免上一用例污染）
- 大文件和 resume 用例需要 30+ 秒，整体脚本预计 3~5 分钟
- chinese 用例：脚本本身保存为 utf-8 编码，path 拼接用 `/` 而非反斜杠
