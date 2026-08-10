# 审计报告：5.3 回环检测（LoopGuard）— 重审

> 审计员：审计员-GLM 5.1
> 审计时间：2026-05-19 23:18:59
> 任务卡版本：5.3-v1
> 结论：**PASS**
> 前次结果：REJECT（B1: mark 路径错误）

## 1. 基本检查

| 项 | 结果 |
|----|------|
| 版本校验 | ✅ task-card 5.3-v1 = self-check 5.3-v1 |
| 偏离声明 | G1（logger 方式），已声明 ✅ |
| 测试运行 | 16/16 全绿（独立运行） |
| 行数限制 | ✅ loop_guard.py 99 行，manager.py 288 行，manager_runtime.py 234 行（均 ≤300） |
| 文件范围 | ✅ 4 个文件变更均在声明内 |

## 2. B1 修复验证

| 项 | 修复前 | 修复后 | 状态 |
|----|--------|--------|------|
| _run_task mark 路径 | `mark(task.event.src_path)` | `mark(target_path)` via `_calc_target_path` | ✅ |
| 跨侧回声测试 | 无 | TestCrossSideEcho 3 个测试 | ✅ |

**`_calc_target_path` 实现**（L61-83）：
- source_id 以 `:A` 结尾 → `folder_b / rel_path` ✅
- source_id 以 `:B` 结尾 → `folder_a / rel_path` ✅
- ValueError 时返回 None，mark 跳过 ✅（合理降级：路径无法计算时不标记，pause/resume 仍作为第一道防线）

**跨侧回声测试**：
- A→B 方向 mark 目标侧 ✅
- 反向验证 mark 源路径无法捕获回声 ✅
- B→A 方向 mark 目标侧 ✅

## 3. 接口一致性

| 接口 | task-card | 实现 | 匹配 |
|------|-----------|------|------|
| LoopGuard.__init__(ttl_seconds=5.0) | ✅ | ✅ | ✅ |
| LoopGuard.mark(path: Path) -> None | ✅ | ✅ | ✅ |
| LoopGuard.is_loop(path: Path) -> bool | ✅ | ✅ | ✅ |
| LoopGuard.clear_expired() -> None | ✅ | ✅ | ✅ |
| LoopGuard.__len__() -> int | ✅ | ✅ | ✅ |
| manager.__init__ 创建 _loop_guard | ✅ | ✅ L102 | ✅ |
| _make_watchers callback is_loop 过滤 | ✅ | ✅ L162 | ✅ |
| _run_task 同步前 mark(target_path) | ✅ | ✅ L49-51 | ✅ |
| _dispatch_loop 每 60 秒 clear_expired | ✅ | ✅ L30-32 | ✅ |

## 4. 一般性问题

### G1：logger 使用方式与 task-card 接口契约不一致（已声明偏离）

**偏离声明**：self-check §2 已声明，理由为"项目所有现有模块均使用 `logging.getLogger(__name__)`"。

**审计员评价**：偏离合理，与项目惯例一致，功能等价。接受。

## 5. 设计决策落地验证

| 决策 | 落地 | 备注 |
|------|------|------|
| D1 路径标准化 normcase | ✅ L92 | resolve+normcase，OSError 降级 |
| D2 TTL 默认 5 秒 | ✅ L25 | |
| D3 存储结构 dict[str, float] | ✅ L28 | |
| D4 清理频率 60 秒 | ✅ L30-32 | |
| D5 与 pause/resume 双重保险 | ✅ | mark(target_path) + pause 双保险 |
| D6 线程安全 Lock | ✅ | 所有公共方法均有锁 |

## 6. 验收标准逐项

| # | 标准 | 结果 | 备注 |
|---|------|------|------|
| A1 | loop_guard.py 存在 LoopGuard 类 | ✅ | |
| A2 | mark 记录标准化路径和时间 | ✅ | |
| A3 | is_loop TTL 内返回 True | ✅ | |
| A4 | is_loop TTL 过期返回 False | ✅ | |
| A5 | 未 mark 路径返回 False | ✅ | |
| A6 | normcase 大小写无关 | ✅ | |
| A7 | resolve 失败不崩溃 | ✅ | |
| A8 | clear_expired 移除过期条目 | ✅ | |
| A9 | clear_expired 后 len 正确 | ✅ | |
| A10 | __len__ 返回有效标记数 | ✅ | |
| A11 | 所有公共方法线程安全 | ✅ | |
| A12 | _make_watchers callback is_loop 过滤 | ✅ | |
| A13 | _run_task mark(target_path) | ✅ | 修复后正确 |
| A14 | _dispatch_loop 60 秒 clear_expired | ✅ | |
| A15 | 日志走 get_app_logger | ⚠️ | 偏离已声明，功能等价 |
| A16 | 类型注解 + docstring | ✅ | |
| A17 | loop_guard.py ≤ 300 行 | ✅ | 99 行 |
| A18 | manager_runtime.py ≤ 300 行 | ✅ | 234 行 |
| A19 | pytest 全绿 | ✅ | 16/16 |

## 7. 测试覆盖评估

- 基础行为：4 测试 ✅
- clear_expired：3 测试 ✅
- __len__：2 测试 ✅
- resolve 降级：2 测试 ✅
- 线程安全：1 测试 ✅
- callback 集成：1 测试 ✅
- **跨侧回声（新增）**：3 测试 ✅

覆盖充分，前次缺失的跨侧场景已补充。

## 8. 结论

**PASS** — B1 阻塞性问题已修复，`_calc_target_path` 实现正确，跨侧回声测试补充完整。G1 偏离已声明且合理。

REJECT 累计：1（本轮清零）
