# 审计报告：2.7 文件监控器（watchdog 封装）

> 审计员：auditor-window
> 审计时间：2026-05-18 23:44:30
> 任务卡版本：2.7-v1
> 审计结论：**PASS**

## 1. 版本校验

task-card 版本 `2.7-v1` = self-check 版本 `2.7-v1` ✅

## 2. 测试独立运行

```
pytest tests/unit/test_watcher.py -v → 11 passed in 4.07s
```

## 3. 验收清单逐条验证

| # | 验收标准 | 结果 | 依据 |
|---|---------|------|------|
| 1 | FileEvent 6 字段，frozen=True, slots=True | ✅ | L20-29, test_file_event_shape |
| 2 | FolderWatcher 5 方法 + JOIN_TIMEOUT | ✅ | L35, L52-85 |
| 3 | 所有公共方法有类型注解 + docstring | ✅ | L44, L53, L64, L76, L80, L84 |
| 4 | 创建文件触发 created 事件 | ✅ | L120, test_created_event |
| 5 | 修改文件触发 modified 事件 | ✅ | L123, test_modified_event |
| 6 | 删除文件触发 deleted 事件 | ✅ | L126, test_deleted_event |
| 7 | 重命名文件触发 moved 事件，dest_path 不为 None | ✅ | L128-134, test_moved_event |
| 8 | 子目录内事件被捕获（recursive=True） | ✅ | L59, test_recursive_subdirectory_event |
| 9 | 排除模式匹配的事件不回调 | ✅ | L108-111, test_exclude_filter_blocks_matching_events |
| 10 | pause() 后事件不回调；resume() 后恢复 | ✅ | L94, test_pause_and_resume |
| 11 | is_paused() 返回当前状态 | ✅ | L85, test_is_paused |
| 12 | 重复 start() 抛 RuntimeError | ✅ | L54-55, test_repeated_start_raises |
| 13 | 重复 stop() 不抛异常 | ✅ | L66-67, test_repeated_stop_is_noop_and_thread_exits |
| 14 | stop() 后 observer 线程退出 | ✅ | L70-73, test_repeated_stop_is_noop_and_thread_exits |
| 15 | FileEvent.source_id 与构造参数一致 | ✅ | test_created_event |
| 16 | FileEvent.timestamp 是合理近似当前时间 | ✅ | test_created_event |
| 17 | 文件 ≤ 300 行，方法 ≤ 50 行，无裸 print | ✅ | 135 行，最长 ~20 行 |
| 18 | pytest 全绿 | ✅ | 11 passed |

## 4. 接口契约一致性

| 接口 | 任务卡 | 实际 | 一致 |
|------|--------|------|------|
| FileEvent 字段 | 6 个 | 一致 | ✅ |
| FileEvent frozen+slots | True | 一致 | ✅ |
| FolderWatcher.__init__ | `(root, source_id, callback, exclude_filter) -> None` | 一致 | ✅ |
| FolderWatcher.start | RuntimeError on repeat | 一致 | ✅ |
| FolderWatcher.stop | 幂等 + JOIN_TIMEOUT | 一致 | ✅ |
| FolderWatcher.pause/resume | 幂等 | 一致 | ✅ |
| FolderWatcher.is_paused | `() -> bool` | 一致 | ✅ |
| JOIN_TIMEOUT | 5.0 | 5.0 | ✅ |

## 5. 关键决策验证

| 决策 | 实现 | 结果 |
|------|------|------|
| 用 watchdog | Observer + FileSystemEventHandler | ✅ |
| pause 实现 | threading.Event + handler 内检查 | ✅ |
| 排除过滤在 handler 内做 | _dispatch 前 _is_excluded | ✅ |
| FileEvent frozen+slots | dataclass(frozen=True, slots=True) | ✅ |
| stop 超时不抛异常 | WARNING + 强制返回 | ✅ |
| timestamp 用 time.time() | L103 | ✅ |
| 中文路径日志用 repr | WARNING %r | ✅ |
| pyproject.toml 追加 watchdog | L10 | ✅ |

## 6. 范围检查

| 变更 | 类型 | 是否越界 |
|------|------|---------|
| src/core/watcher.py | 新增 | ✅ 任务卡产物 |
| tests/unit/test_watcher.py | 新增 | ✅ 任务卡产物 |
| pyproject.toml | 修改 | ✅ 任务卡要求 |
| PROGRESS.md | 修改 | ✅ 流程文档 |

无越界变更。

## 7. 一般性问题

1. **docs 遗留变更**：auditor-instructions.md, executor-instructions.md, planner-instructions.md 有未提交修改，非本步骤产物。
2. **sys.path.insert 反模式**：test_watcher.py L8，与项目惯例一致但属于遗留问题。

## 8. 结论

**PASS** — 验收清单 18 条全部通过，接口契约完全一致，关键决策正确实现，代码质量达标，无越界变更。
