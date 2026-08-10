# 审计报告：5.1 IO 优先级与并发控制

> 审计员：auditor-window
> 审计时间：2026-05-19 22:45:18
> 任务卡版本：5.1-v1
> self-check 版本：5.1-v1
> 版本校验：✅ 一致

---

## 审计结论：PASS

| 项 | 值 |
|----|-----|
| 步骤 | 5.1 IO 优先级与并发控制 |
| 结论 | **PASS** |
| REJECT 累计 | 0 |
| 阻塞性问题 | 0 |
| 一般性问题 | 0 |

---

## 1. 测试验证

| 项 | 结果 |
|----|------|
| 运行命令 | `python -m pytest tests/unit/test_system.py -v` |
| 通过/总计 | 20/20 |
| 失败 | 0 |
| 独立运行 | ✅ |

测试覆盖：

| 测试类 | 用例数 | 覆盖要点 |
|--------|--------|----------|
| TestSetLowPriorityIo | 4 | SetPriorityClass+BEGIN、非 Windows、API 失败、异常 |
| TestRestoreNormalPriority | 2 | SetPriorityClass+END、非 Windows |
| TestLowPriorityContext | 2 | 进入 set/退出 restore、异常时仍 restore |
| TestIsSlowDisk | 5 | 慢盘/快盘、缓存复用、缓存过期、异常返回 False、临时文件清理 |
| TestClearSlowDiskCache | 1 | 清缓存后重测 |
| TestEffectiveWorkers | 2 | 慢盘→1、快盘→max_workers |
| TestPlatformCompat | 3 | 非 Windows 三 API 均不抛异常 |

---

## 2. 接口一致性

| 接口 | task-card | 代码 | 一致 |
|------|-----------|------|------|
| set_low_priority_io() -> bool | ✅ | ✅ L33-53 | ✅ |
| restore_normal_priority() -> bool | ✅ | ✅ L56-76 | ✅ |
| low_priority_context() -> Iterator[None] | ✅ | ✅ L79-86 | ✅ |
| is_slow_disk(path, cache_ttl=300) -> bool | ✅ | ✅ L93-123 | ✅ |
| clear_slow_disk_cache() -> None | ✅ | ✅ L126-129 | ✅ |
| PROCESS_MODE_BACKGROUND_BEGIN | 0x00100000 | 0x00100000 L18 | ✅ |
| PROCESS_MODE_BACKGROUND_END | 0x00200000 | 0x00200000 L19 | ✅ |
| ManagerRuntimeMixin._effective_workers(target_path) -> int | ✅ | ✅ L194-202 | ✅ |
| _dispatch_loop 包入 low_priority_context | ✅ | ✅ L23 | ✅ |

---

## 3. 设计决策验证

| # | 决策 | 选择 | 代码落地 | 判定 |
|---|------|------|----------|------|
| D1 | API 调用方式 | ctypes.windll.kernel32 | L41-44, L64-67 | ✅ |
| D2 | 慢盘检测 | 1KB 写+fsync 计时 | L159-165 | ✅ |
| D3 | 慢盘阈值 | >50ms | L22 `_SLOW_DISK_THRESHOLD_S = 0.05` | ✅ |
| D4 | 上下文管理 | @contextmanager | L79-86, try/finally | ✅ |
| D5 | CPU 优先级不动 | — | 代码无 CPU 相关调用 | ✅ |
| D6 | 慢盘缓存 | 模块级 dict+Lock | L25-26 `_slow_disk_cache` + `_slow_disk_cache_lock` | ✅ |

---

## 4. 验收标准逐项检查

| # | 标准 | 代码 | 判定 |
|---|------|------|------|
| 1 | system.py 存在，含 5 个公共函数 | ✅ 174 行，5 公共 + 2 常量 | ✅ |
| 2 | set_low_priority_io() Win 调 SetPriorityClass，非 Win 返回 False | L38-53 | ✅ |
| 3 | restore_normal_priority() 调用 END | L64-67 | ✅ |
| 4 | low_priority_context() 是 contextmanager | L79-86 | ✅ |
| 5 | low_priority_context() 异常时仍恢复（finally） | L85-86 `finally: restore_normal_priority()` | ✅ |
| 6 | is_slow_disk() 用 1KB 写+fsync 计时 | L159-165 | ✅ |
| 7 | 同一磁盘 5 分钟内复用缓存 | L106-111 | ✅ |
| 8 | 临时文件用后清理 | L170-174 `finally: unlink` | ✅ |
| 9 | 写测试异常时返回 False | L167-169 | ✅ |
| 10 | clear_slow_disk_cache() 清除全部缓存 | L128-129 | ✅ |
| 11 | _dispatch_loop 整体包入 low_priority_context | L23 | ✅ |
| 12 | 调度循环退出时 IO 优先级正确恢复 | L23 `with` 块退出自动恢复 | ✅ |
| 13 | _effective_workers 慢盘返回 1 | L200-201 | ✅ |
| 14 | 测试用 mock ctypes | ✅ | ✅ |
| 15 | 无裸 print | ✅ | ✅ |
| 16 | 公共函数有类型注解 + docstring | ✅ | ✅ |
| 17 | system.py ≤ 300 行，函数 ≤ 50 行 | 174 行，最长 37 行 | ✅ |
| 18 | manager.py/manager_runtime.py ≤ 300 行 | 286/205 行 | ✅ |
| 19 | pytest 全绿 | 20/20 | ✅ |

---

## 5. 编码规范

| 项 | 检查 | 判定 |
|----|------|------|
| 文件行数 | system.py 174 行（≤300） | ✅ |
| 函数行数 | 最长 `_measure_disk_speed` 28 行（≤50） | ✅ |
| 裸 print | 无 | ✅ |
| 吞异常 | 无（is_slow_disk 外层 catch 记日志返回 False） | ✅ |
| 类型注解 | 所有公共函数齐全 | ✅ |
| docstring | 所有公共函数齐全 | ✅ |

---

## 6. 范围控制

| 文件 | 类型 | self-check 声明 | 判定 |
|------|------|------------------|------|
| src/utils/system.py | 新增 | ✅ | ✅ |
| src/manager_runtime.py | 修改 | ✅ | ✅ |
| tests/unit/test_system.py | 新增 | ✅ | ✅ |
| PROGRESS.md | 其他角色 | — | ✅ |
| docs/ | 其他角色 | — | ✅ |
| pyproject.toml | 历史遗留 | — | ✅ |

无越界变更。

---

## 7. 偏离分析

### 偏离 1：is_slow_disk 外层 try-except

- **声明**：`is_slow_disk` 在 `_measure_disk_speed` 外层加了 try-except，比任务卡描述更防御
- **判定**：合理扩展。`_measure_disk_speed` 内部虽有 try-except，但外层再兜底可防缓存写入时异常

### 偏离 2：_effective_workers 未接入信号量限流

- **声明**：`_effective_workers` 仅供调用，未接入 `_run_task` 的信号量限流
- **判定**：任务卡标注"可选"，不违规。目前 `_effective_workers` 方法已存在，后续可按需接入

---

## 8. 发现的问题

无阻塞性或一般性问题。

---

## 9. 改进建议（?planner）

| # | 建议 |
|---|------|
| S1 | `_effective_workers` 目前未被 `_run_task` 调用，建议后续步骤（5.2 或 5.3）考虑接入信号量限流以真正生效 |

---

## 10. 技术债务

无新增。
