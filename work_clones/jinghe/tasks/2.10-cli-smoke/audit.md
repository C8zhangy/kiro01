# 审计报告：2.10 端到端集成验证（CLI）

> 审计员：auditor-window
> 审计时间：2026-05-19 07:47:38
> 任务卡版本：2.10-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

## 1. 版本校验

task-card 版本 `2.10-v1` = self-check 版本 `2.10-v1` ✅

## 2. 测试独立运行

```
python tests/integration/cli_smoke.py → 14/14 PASS，退出码 0
```

## 3. 验收清单逐条验证

| # | 验收标准 | 结果 | 依据 |
|---|---------|------|------|
| 1 | cli_smoke.py 存在，14 个 case 函数 + main + 4 个辅助函数 | ✅ | 14 case_*(L78-203) + main(L206) + setup/teardown/wait_until/run_case(L32-75) |
| 2 | 所有公共函数有类型注解 + docstring | ✅ | 逐一检查，均完整 |
| 3 | `python tests/integration/cli_smoke.py` 可独立执行 | ✅ | 独立运行 14/14 PASS，退出码 0 |
| 4 | 主流程 setup→mgr→14用例→shutdown→teardown | ✅ | L206-230 main() |
| 5 | 每个用例打印 `[i/14] 名称 ... PASS/FAIL` | ✅ | L70-74 run_case() |
| 6 | 末尾打印总计 | ✅ | L225 |
| 7 | 全通过退出码 0，失败退出码 1 | ✅ | L226 |
| 8 | 不污染 %APPDATA% | ✅ | L34 tempfile.mkdtemp + L235-236 临时 cfg/state |
| 9 | 大文件不入 git（.gitignore 追加） | ✅ | .gitignore L12 |
| 10 | 失败打印 traceback 不中断后续 | ✅ | L72-74 try/except + traceback.print_exc |
| 11 | try/finally 兜底 teardown | ✅ | L227-230 |
| 12 | 文件 ≤ 300 行 | ✅ | 283 行 |
| 13 | 函数 ≤ 50 行 | ✅ | 最长 main() ~24 行 |
| 14 | 无裸 print（测试输出允许） | ✅ | 所有 print 属于测试报告 |

## 4. 接口契约一致性

| 接口 | 任务卡 | 实际 | 一致 |
|------|--------|------|------|
| setup_test_env | `-> tuple[Path, Path, Path]` | L32 | ✅ |
| teardown_test_env | `(work_dir: Path) -> None` | L41 | ✅ |
| wait_until | `(predicate, timeout=10.0, interval=0.3) -> bool` | L45-59 | ✅ |
| run_case | `(name: str, func) -> bool` | L61 | ✅ |
| 14 个 case_* | `(a: Path, b: Path) -> bool` | L78-203 | ✅ |
| main | `-> int` | L206 | ✅ |
| `__name__` 入口 | `sys.exit(main())` | L282-283 | ✅ |

## 5. 关键决策验证

| 决策 | 实现 | 结果 |
|------|------|------|
| 不用 pytest | 独立脚本，直接 `python ...` 运行 | ✅ |
| 临时目录 tempfile.mkdtemp | L34 `prefix="jinghe_smoke_"` | ✅ |
| 配置文件隔离 | L235-236 临时 cfg.toml + state.json | ✅ |
| wait_until 轮询 | L45-59，含异常容忍 | ✅ |
| 大文件 100MB | L23 `100 * 1024 * 1024` | ✅ |
| 失败继续跑 | L72-74 try/except 包裹 | ✅ |
| 输出格式 `[i/N] 名称 ... PASS/FAIL` | L70-74 | ✅ |
| 中断恢复用例 shutdown+recover | L186-196 | ✅ |
| 冲突用例 os.utime 设定 mtime | L178-183 | ✅ |
| 排除用例 sleep 5 秒 | L201-202 | ✅ |

## 6. 偏离声明评估

self-check 声明无偏离，实际也无偏离。✅

## 7. 范围检查

| 变更 | 类型 | 是否越界 |
|------|------|---------|
| tests/integration/cli_smoke.py | 新增 | ✅ 任务卡产物 |
| .gitignore | 修改 | ✅ 任务卡要求（追加排除规则） |
| PROGRESS.md | 修改 | ✅ 流程文档 |

无未声明变更。

## 8. 一般性问题

1. **sys.path.insert 反模式**：L15，遗留问题（D1 已记录）。
2. **访问 SyncManager 私有属性**：L254 `_wait_idle` 访问 `manager._queue` 和 `manager._futures`，跨模块访问私有成员。功能性无问题（仅用于 idle 检测），但破坏封装。建议后续为 SyncManager 添加 `is_idle()` 公共方法。改进建议，非阻塞。
3. **`_require` 返回类型 `object`**：L278-280，类型提示不精确，可用 `TypeVar` 泛型改进。改进建议，非阻塞。

## 9. 结论

**PASS** — 验收清单 14 条全部通过，接口契约完全一致，关键决策正确实现，独立运行测试 14/14 PASS，无偏离，无阻塞性问题。3 条一般性改进建议（私有属性访问、类型提示）供后续参考。
