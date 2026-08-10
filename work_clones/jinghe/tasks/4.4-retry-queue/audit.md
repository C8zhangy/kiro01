# 审计报告：4.4 重试队列（文件锁定）

> 审计员：auditor-window
> 审计时间：2026-05-19 22:31:47
> 任务卡版本：4.4-v1
> self-check 版本：4.4-v1
> 版本校验：✅ 一致

---

## 审计结论：PASS

| 项 | 值 |
|----|-----|
| 步骤 | 4.4 重试队列（文件锁定） |
| 结论 | **PASS** |
| REJECT 累计 | 0 |
| 阻塞性问题 | 0 |
| 一般性问题 | 1 |

---

## 1. 测试验证

| 项 | 结果 |
|----|------|
| 运行命令 | `python -m pytest tests/unit/test_retry_queue.py -v` |
| 通过/总计 | 15/15 |
| 失败 | 0 |
| 独立运行 | ✅ |

测试覆盖：

| 测试类 | 用例数 | 覆盖要点 |
|--------|--------|----------|
| TestQueueOperations | 7 | add 新条目、add 重复合并、remove 存在/不存在、get_pending 快照、len 空/非空、next_retry 未来时间 |
| TestLifecycle | 3 | start/stop、start 幂等、stop 幂等 |
| TestRetrySuccess | 2 | 成功回调调用、成功后移除条目 |
| TestRetryFailure | 2 | retry_count 递增、max_retries 移除 |
| TestConcurrency | 1 | 多线程 add/remove 无报错 |

---

## 2. 接口一致性

| 接口 | task-card | 代码 | 一致 |
|------|-----------|------|------|
| RetryItem(pair_id, src, dst, operation, retry_count=0, next_retry=0.0, last_error="") | ✅ | ✅ L18-27 | ✅ |
| RetryQueue.__init__(on_retry_success, max_retries=30, interval_seconds=10) | ✅ | ✅ L42-54 | ✅ |
| RetryQueue.start() | ✅ | ✅ L60-72 | ✅ |
| RetryQueue.stop() | ✅ | ✅ L74-80 | ✅ |
| RetryQueue.add(pair_id, src, dst, operation, error) | ✅ | ✅ L86-121 | ✅ |
| RetryQueue.remove(src) | ✅ | ✅ L123-127 | ✅ |
| RetryQueue.get_pending() | ✅ | ✅ L129-132 | ✅ |
| RetryQueue.__len__() | ✅ | ✅ L134-137 | ✅ |

---

## 3. 设计决策验证

| # | 决策 | 选择 | 代码落地 | 判定 |
|---|------|------|----------|------|
| D1 | 回调模式 | `on_retry_success` 回调 | L196-200，回调异常不崩溃 | ✅ |
| D2 | 文件可读检测 | `open(src, 'rb')` 立即关闭 | L168-169 `with open(item.src, "rb"): pass` | ✅ |
| D3 | 重试循环等待 | `Event.wait(timeout=1)` | L150 `self._stop_flag.wait(timeout=1)` | ✅ |
| D4 | 去重 key | `str(src)` → `as_posix()` | L103 `src.as_posix()` | ✅ |
| D5 | 超时放弃 | WARNING 日志 + 移除 | L178-182，日志含路径和重试次数 | ✅ |
| D6 | 线程安全 | Lock 保护 _items | L52 `threading.Lock()`，所有访问 `with self._lock` | ✅ |
| D7 | daemon 线程 | True | L68 `daemon=True` | ✅ |

---

## 4. 验收标准逐项检查

| # | 标准 | 代码 | 判定 |
|---|------|------|------|
| 1 | src/retry_queue.py 存在，含 RetryItem + RetryQueue | ✅ 200 行 | ✅ |
| 2 | start() 启动 daemon 线程，幂等 | L62-63 判断 is_alive | ✅ |
| 3 | stop() 设置 Event 并 join，幂等 | L76-79，join timeout | ✅ |
| 4 | add() 新文件，retry_count=0，next_retry=now+interval | L113-120 | ✅ |
| 5 | add() 同一 src 合并 | L105-111，保留 retry_count | ✅ |
| 6 | remove(src) 不存在不报错 | L127 `pop(key, None)` | ✅ |
| 7 | get_pending() 返回深拷贝 | L132 `copy.deepcopy` | ✅ |
| 8 | len() 返回当前条目数 | L134-137 | ✅ |
| 9 | 重试循环每秒检查 | L150 `wait(timeout=1)` | ✅ |
| 10 | ready: open 成功 → 回调 → 移除 | L168-194 | ✅ |
| 11 | ready: open 失败 → retry_count += 1 | L175 | ✅ |
| 12 | retry_count >= max_retries → WARNING + 移除 | L177-182 | ✅ |
| 13 | 重试循环异常不崩溃 | L146-149 外层 try-except | ✅ |
| 14 | Event.wait(1) 替代 sleep | L150 | ✅ |
| 15 | Lock 保护所有 _items 访问 | add/remove/get_pending/len/_try_one | ✅ |
| 16 | manager_executor PermissionError 分支调 retry_queue.add() | L136-143 直接异常 + L153-159 result.error | ✅ |
| 17 | 无裸 print | ✅ 全部走 logger | ✅ |
| 18 | 公共函数有类型注解 + docstring | ✅ | ✅ |
| 19 | retry_queue.py ≤ 300 行，函数 ≤ 50 行 | 200 行，最长 37 行 | ✅ |
| 20 | pytest 全绿 | 15/15 | ✅ |

---

## 5. 编码规范

| 项 | 检查 | 判定 |
|----|------|------|
| 文件行数 | retry_queue.py 200 行（≤300） | ✅ |
| 函数行数 | 最长 `_try_one` 37 行（≤50） | ✅ |
| 裸 print | 无 | ✅ |
| 吞异常 | 无（回调异常仅 log 不崩溃） | ✅ |
| 类型注解 | 所有公共函数齐全 | ✅ |
| docstring | 所有公共函数齐全 | ✅ |

---

## 6. 范围控制

| 文件 | 类型 | self-check 声明 | 判定 |
|------|------|------------------|------|
| src/retry_queue.py | 新增 | ✅ | ✅ |
| src/manager_executor.py | 修改 | ✅ | ✅ |
| tests/unit/test_retry_queue.py | 新增 | ✅ | ✅ |
| PROGRESS.md | 其他角色 | — | ✅ |
| docs/ | 其他角色 | — | ✅ |
| pyproject.toml | 历史遗留 | — | ✅ |

无越界变更。

---

## 7. 偏离分析

### 偏离 1：manager_executor 两种 PermissionError 路径

- **声明**：`_copy_file` 同时处理 `syncer.copy_file()` 直接抛出和 `result.error` 返回两种 PermissionError
- **判定**：合理扩展。Syncer 可通过两种方式返回错误，两种路径都接入 retry_queue 比任务卡描述更完整

### 偏离 2：Optional/TYPE_CHECKING 导入合并

- **声明**：`Optional` 和 `TYPE_CHECKING` 从 typing 合并到同一行
- **判定**：纯格式调整，无功能影响

---

## 8. 发现的问题

### 一般性问题

| # | 问题 | 严重度 | 位置 |
|---|------|--------|------|
| G1 | L167 注释"用独占模式打开源文件"不准确——实际是共享读模式 `open(rb)`，代码实现与 D2 一致但注释误导 | 🟡 | retry_queue.py:167 |

### 改进建议

| # | 建议 |
|---|------|
| S1 | 修正 L167 注释为"尝试以读模式打开源文件，能打开说明锁已释放" |

---

## 9. 改进建议（?planner）

无。

---

## 10. 技术债务

无新增。
