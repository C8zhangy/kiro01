# 任务卡：5.4 启动恢复（断点续传 + 离线差异）

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-19 23:22:40
> 任务卡版本：5.4-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.4

## 1. 任务范围

做：
- 重写 `src/manager.py` 中 `SyncManager.recover()` 方法（当前是简单骨架）
- 新增 3 个私有方法：`_recover_in_progress`、`_recover_pending_failed`、`_recover_offline_diff`
- 新增 `tests/unit/test_startup_recovery.py`

不做：
- 不改 SyncState 持久化格式（已有 in_progress / pending_failed 字段）
- 不改 Syncer 接口
- 不集成到 GUI tooltip 显示（后续整合时加）
- 不做阻塞式恢复（离线差异在后台线程）

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.5 | `Syncer.copy_file(src, dst, stop_flag)` 支持 offset 续传 |
| 2.8 | `SyncState.get_pair(pair_id)` → `PairState`（含 in_progress, pending_failed） |
| 2.9 | `SyncManager._enqueue_event()`, `_make_task()` |
| 4.4 | `RetryQueue.add(pair_id, src, dst, operation, error)` |

## 3. 接口契约

```python
# SyncManager 中的恢复方法

def recover(self) -> None:
    """启动恢复：断点续传 + 失败重试 + 离线差异。

    调用时机：start() 之后、watcher 启动之前。
    不阻塞主线程，离线差异在后台线程中执行。
    """

def _recover_in_progress(self, pair_id: str) -> int:
    """恢复 in_progress 条目（断点续传 or 重头复制）。

    Args: pair_id: 同步对 ID。
    Returns: 提交的恢复任务数。
    """

def _recover_pending_failed(self, pair_id: str) -> int:
    """将 pending_failed 条目重新加入 RetryQueue。

    Args: pair_id: 同步对 ID。
    Returns: 加入 RetryQueue 的条目数。
    """

def _recover_offline_diff(self, pair_id: str) -> None:
    """后台线程执行全量比对，补齐离线期间的差异。

    Args: pair_id: 同步对 ID。
    """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 离线差异线程 | daemon Thread per pair | 不阻塞 GUI 启动 | 多 pair 并行但各自独立 |
| 离线差异策略 | 合集模式（不删除任何一边） | 安全优先，用户首次同步已选策略 | both_diff 用时间戳新覆盖旧 |
| in_progress tmp 校验 | tmp.size > src.size → 清理重来 | 残留无效数据 | tmp 不存在时从头复制 |
| pending_failed 恢复 | 直接加 RetryQueue | RetryQueue 已有节流和超时 | 不重复 add |
| 队列满时 | 用 `_queue.put(block=True, timeout=5)` | 不丢任务 | 阻塞时间上限 5s 避免死锁 |
| 恢复顺序 | in_progress → failed → offline_diff | 先处理已知任务，再扫描新差异 | — |

## 5. 验收标准

- [ ] recover() 遍历所有已注册的 pair
- [ ] recover() 跳过 disabled pair
- [ ] _recover_in_progress: src 不存在 → 清理 tmp + 移除 state 条目
- [ ] _recover_in_progress: tmp 不存在 → 提交从头复制任务
- [ ] _recover_in_progress: tmp.size > src.size → 清理 tmp + 重头复制
- [ ] _recover_in_progress: tmp.size <= src.size → 提交续传任务（offset=tmp.size）
- [ ] _recover_in_progress: 返回提交的任务数
- [ ] _recover_pending_failed: 将 pending_failed 条目加入 RetryQueue
- [ ] _recover_pending_failed: 返回加入的条目数
- [ ] _recover_pending_failed: 恢复后清除 state 中的 pending_failed
- [ ] _recover_offline_diff: 在后台 daemon 线程中执行
- [ ] _recover_offline_diff: 扫描完成后日志记录差异数量
- [ ] _recover_offline_diff: only_in_a → 复制到 B
- [ ] _recover_offline_diff: only_in_b → 复制到 A
- [ ] _recover_offline_diff: both_diff → 时间戳新覆盖旧
- [ ] _recover_offline_diff: 扫描期间 stop_flag 设置时提前退出
- [ ] 多 pair 的恢复互不干扰
- [ ] 无裸 print，日志走 sync_logger / app_logger
- [ ] 公共方法有类型注解 + docstring
- [ ] manager.py 修改后仍 ≤ 300 行（若超则拆分到 manager_recovery.py）
- [ ] pytest tests/unit/test_startup_recovery.py -v 全绿

## 6. 测试要点

- recover: 空 state（无 pair）→ 不报错
- recover: disabled pair → 跳过
- _recover_in_progress: src 不存在 → 清理
- _recover_in_progress: tmp 不存在 → 从头复制（mock enqueue 验证）
- _recover_in_progress: tmp 过大 → 清理 + 从头
- _recover_in_progress: tmp 正常 → 续传（mock 验证 offset）
- _recover_pending_failed: 3 条 failed → RetryQueue.add 调用 3 次
- _recover_pending_failed: 恢复后 state 中 pending_failed 为空
- _recover_offline_diff: mock Comparator.diff 返回 only_in_a → 提交复制
- _recover_offline_diff: stop_flag 设置 → 提前退出不处理
- 并发安全: 多 pair 恢复不互相干扰（各自线程）
