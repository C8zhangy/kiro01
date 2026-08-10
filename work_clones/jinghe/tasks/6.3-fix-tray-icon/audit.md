# 审计报告：6.3-fix 托盘图标不显示修复

> 审计员：审计员
> 审计时间：2026-05-20 09:52:10
> 任务卡版本：6.3-fix-v1
> 审计次数：1

## 结论：PASS

## 验收标准逐项核对

| # | 验收标准 | 结果 | 说明 |
|---|---------|------|------|
| 1 | `ICON_SIZE` 顶部常量已删除 | ✅ | 0 匹配 |
| 2 | `_load_icon` 使用 `GetSystemMetrics(SM_CXSMICON)` + `SM_CYSMICON` | ✅ | L165-166 |
| 3 | `_load_icon` 的 `LoadImage` 使用动态 cx/cy | ✅ | L168 |
| 4 | `show()` 中 NIM_ADD 成功后调用 `self._set_version()` | ✅ | L64 |
| 5 | `_set_version()` 方法存在，调用 `Shell_NotifyIcon(4, nid)` | ✅ | L187-196, NIM_SETVERSION 常量 |
| 6 | `_set_version()` 异常时仅 warning 日志不抛出 | ✅ | L195-196 try/except |
| 7 | `run()` 不再使用 `PumpWaitingMessages()` | ✅ | 0 匹配 |
| 8 | `run()` 使用 `PeekMessage(None, 0, 0, PM_REMOVE)` | ✅ | L110 |
| 9 | `run()` 有消息时 TranslateMessage + DispatchMessage | ✅ | L112-113 |
| 10 | `run()` 无消息时 sleep(0.02) | ✅ | L115 |
| 11 | `run()` 仍检查 `self._stop_flag` | ✅ | L109 while not |
| 12 | `run()` 在 `not self._shown` 时 raise RuntimeError | ✅ | L107-108 |
| 13 | 文件 ≤ 300 行，函数 ≤ 50 行 | ✅ | 300行, 最长28行(__init__) |
| 14 | 无裸 print | ✅ | 0 匹配 |
| 15 | 公共函数类型注解+docstring 完整 | ✅ | 9/9 |
| 16 | exe 打包后双击托盘出现图标 | ⏳ | 需真实 exe 验证 |
| 17 | 右键图标弹出菜单 | ⏳ | 需真实 exe 验证 |
| 18 | 无 crash.log 新增内容 | ⏳ | 需真实 exe 验证 |

**自动验证：15/15 通过。3 项需真实 exe 人工验证，不阻塞。**

## 测试结果

- tests/unit/test_tray.py: **23/23 PASSED** (0.78s)
- 含新增测试：test_show_sets_notify_icon_version、test_set_version_logs_and_swallows_failure、test_run_dispatches_peeked_message、test_load_icon_uses_system_small_icon_size
- 全单元回归: **396/396 PASSED** (12.86s)

## 代码审查

### 修改 1：动态图标尺寸（L164-175）

- 删除 `ICON_SIZE: int = 16` 常量 → 改用 `win32api.GetSystemMetrics(SM_CXSMICON/SM_CYSMICON)` 获取系统推荐尺寸
- `LoadImage` 使用动态 `cx`/`cy` → 高 DPI 下正确缩放
- fallback 到 `_load_default_icon()` 保持不变

### 修改 2：NIM_SETVERSION（L187-196）

- `_set_version()` 在 `show()` NIM_ADD 成功后立即调用（L64）
- 使用 10 元素 tuple `nid = (hwnd, NID_ID, 0, 0, 0, "", "", NOTIFYICON_VERSION_4, "", 0)`
- NOTIFYICON_VERSION_4=4 放在第 8 位（uTimeout/uVersion 联合字段），与本机 pywin32 兼容
- 异常仅 warning，不阻断主流程 ✅

### 修改 3：消息循环（L105-115）

- `PeekMessage(None, 0, 0, PM_REMOVE)` — hwnd=None 接收当前线程全部消息 ✅
- 有消息时 `TranslateMessage` + `DispatchMessage` ✅
- 无消息时 `sleep(0.02)` — 50fps，CPU 友好 ✅
- `self._stop_flag` 检查保留 ✅

### 偏离说明

| 偏离 | 评估 |
|------|------|
| task-card E2 写 11 项 NID，实际用 10 项 | **合理**：本机 pywin32 对 11 项 tuple 报 TypeError；版本号放 uTimeout/uVersion 联合字段位置正确 |
| 同步修改 tests/unit/test_tray.py | **合理**：旧测试引用 ICON_SIZE 和 PumpWaitingMessages，不更新则测试失败 |

## 一般性问题

无。

## 阻塞问题

无。
