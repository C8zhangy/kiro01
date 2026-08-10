# 审计报告：6.5-fix 退出后进程残留，无法再次启动

> 审计员：GLM-5.1 (CodeBuddy)
> 审计时间：2026-05-20 22:02:03
> 任务卡版本：6.5-fix
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 | 说明 |
|---|---------|---------|------|------|
| 1 | 右键→退出后，任务管理器中进程 2 秒内消失 | 代码审查 + 需人工验证 | ⚠️ 需人工 | 代码逻辑正确：`icon.stop()`→主线程退出→`os._exit(0)`；真实右键退出需人工目视 |
| 2 | 再次双击 exe 正常启动（无"已在运行"提示） | 代码审查 + 需人工验证 | ⚠️ 需人工 | `instance.release()` 在 `_force_exit()` 前调用，Mutex 已释放 |
| 3 | app.log 中无 "DestroyWindow 失败: 拒绝访问" 错误 | 代码审查 + 单测验证 | ✅ 通过 | `_on_exit` 不再从 daemon 线程调用 `stop()/hide()`，`DestroyWindow` 在主线程执行 |
| 4 | app.log 末尾有正常的 "镜合 退出" 日志 | 代码审查 + 单测验证 | ✅ 通过 | `shutdown(config)` 在 `_force_exit()` 前显式调用，日志写入在 `os._exit` 之前 |

**汇总**：2 通过 / 2 需人工验证（结转）

---

## 2. 接口契约一致性

| 改动 | 任务卡要求 | 实际实现 | 一致性 |
|------|-----------|---------|--------|
| `_on_exit` 方法 | 去掉 daemon 线程，改为直接 `self.icon.stop()` | `self.icon.stop()`（tray_app.py:208） | ✅ 一致 |
| `main()` finally | 加 `os._exit(0)` 兜底 + 显式 `shutdown(config)` | `_shutdown_manager` → `shutdown(config)` → `instance.release()` → `_force_exit()`（main.py:137-142） | ✅ 一致 |
| `atexit.register` | 去掉，改为显式调用 | 已去掉，main.py 无 `atexit` 引用 | ✅ 一致 |
| `_force_exit()` | 新增，调用 `os._exit(0)` | `def _force_exit() -> None: os._exit(0)`（main.py:174-176） | ✅ 一致 |

---

## 3. 关键决策实现验证

| 决策 | 任务卡方案 | 实际实现 | 验证结果 |
|------|-----------|---------|---------|
| 退出回调线程 | `_on_exit` 不再用 daemon 线程 | `tray_app.py:206-208` 仅 `self.icon.stop()` | ✅ 通过 |
| 兜底强制退出 | `_force_exit()` 调用 `os._exit(0)` | `main.py:174-176` | ✅ 通过 |
| 退出日志写入 | 显式调用 `shutdown(config)` 代替 atexit | `main.py:139-140` | ✅ 通过 |
| Mutex 释放 | `instance.release()` 在 `_force_exit()` 前 | `main.py:141` 在 `142` 之前 | ✅ 通过 |

关键退出路径验证（`test_main_startup_sequence`）：

```
instance.acquire → state.load → manager.start → tray.run → 
manager.shutdown → shutdown → instance.release → force_exit
```

与代码完全一致。

---

## 4. 代码质量

| 检查项 | main.py | tray_app.py | test_main.py | test_tray_app.py |
|--------|---------|-------------|-------------|-----------------|
| 文件行数 | 196 (≤300 ✅) | 254 (≤300 ✅) | 259 (≤300 ✅) | 495 (>300 ⚠️) |
| 最长函数 | `main()` 43 行 (≤50 ✅) | `__init__` 19 行 (≤50 ✅) | — | — |
| 公共函数类型注解 | ✅ 全部 | ✅ 全部 | — | — |
| 公共函数 docstring | ✅ 全部 | ✅ 全部 | — | — |
| 裸 print | ✅ 无 | ✅ 无 | — | — |
| 吞异常 | ✅ 无 | ✅ 无 | — | — |

**test_tray_app.py 495 行**：超过 300 行惯例。self-check 第 6 节已声明为既有测试债务。本次修改仅替换退出语义相关测试（第 482-496 行），未扩大结构。不阻塞，记入技术债务。

---

## 5. 测试质量

- 目标单测：41 passed（test_main 14 + test_tray_app 27）
- 全量回归：419 passed（单元 414 + 冒烟 4 + 新增 1）
- 关键新增测试：
  - `test_force_exit_uses_os_exit`：验证 `_force_exit()` 调用 `os._exit(0)`
  - `test_exit_callback_stops_icon_without_hiding_from_callback`：验证 `_on_exit` 仅调用 `icon.stop()`，不在回调中调 `stop()/hide()`
  - `test_main_startup_sequence`：验证完整退出路径包含 `shutdown → release → force_exit`
  - `test_main_already_running_shows_message_and_exits`：验证已运行路径也执行 `release → force_exit`

---

## 6. 范围越界检查

task-card 声明范围：`src/gui/tray_app.py` + `src/main.py`

| 文件 | 在范围内？ | 说明 |
|------|-----------|------|
| `src/gui/tray_app.py` | ✅ | `_on_exit` 修改 |
| `src/main.py` | ✅ | `_force_exit` + finally 修改 |
| `tests/unit/test_main.py` | ✅ | 配套单测更新 |
| `tests/unit/test_tray_app.py` | ✅ | 配套单测更新 |
| `dist/镜合.exe` | ✅ | 重新打包验证 |

无范围越界。

---

## 7. 偏离与问题清单

### 阻塞性（Blockers）

无。

### 一般性（General）

| ID | 问题 | 建议 |
|----|------|------|
| G1 | 真实右键退出进程 2 秒消失 + 再次双击无 Mutex 提示，需人工验收 | 结转人工验证 |
| G2 | `test_tray_app.py` 495 行超过 300 行惯例 | 记入技术债务，后续拆分 |

---

## 8. 审计结论

**PASS**

- 阻塞性问题：0
- 一般性问题：2（均为结转人工验收或既存债务，不阻塞）
- 代码变更与 task-card 完全一致
- 退出路径根因修复正确：`_on_exit` 不再从 daemon 线程调用 `stop()`，`_force_exit` 兜底确保进程退出
- 419 passed，代码规范合格

---

## 9. 给执行者的具体修复建议

无需修复。审计通过。
