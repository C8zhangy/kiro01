# 自检报告：6.5-fix 退出后进程残留，无法再次启动

> 执行者：Codex
> 完成时间：2026-05-20 21:57:01
> 任务卡版本：6.5-fix

## 1. 实现产物

| 文件/产物 | 状态 | 行数/大小 | 说明 |
|-----------|------|-----------|------|
| `src/gui/tray_app.py` | 已修改 | 254 行 | `_on_exit()` 不再启动 daemon 线程调用 `self.stop()`，改为同步 `self.icon.stop()`。 |
| `src/main.py` | 已修改 | 196 行 | 去掉 `atexit.register`；`finally` 中显式 `shutdown(config)`、释放单实例锁后调用 `_force_exit()`。 |
| `tests/unit/test_main.py` | 已更新 | 259 行 | 单测 monkeypatch `_force_exit()`，验证显式 shutdown、释放顺序和 `os._exit(0)`。 |
| `tests/unit/test_tray_app.py` | 已更新 | 495 行 | 调整退出回调测试，验证只调用 `icon.stop()` 且不在回调中 `hide()`。该文件超 300 行为既有测试文件状态，本次只替换退出语义相关测试。 |
| `dist/镜合.exe` | 已重建 | 16,173,061 字节（15.42 MB） | `build_exe.bat` 重新打包产物，包含 6.5 修复。 |
| `PROGRESS.md` / `docs/code-map.md` | 已更新 | N/A | 同步记录 6.5 修复状态和退出行为约束。 |

## 2. 验收清单逐条勾选

- [~] 右键 → 退出后，任务管理器中进程 2 秒内消失：代码路径已修复并打包；真实右键菜单退出需要人工目视验证。
- [~] 再次双击 exe 正常启动（无"已在运行"提示）：代码路径释放 Mutex 后 `_force_exit()`，真实双击流程需要人工验证。
- [x] app.log 中无 "DestroyWindow 失败: 拒绝访问" 错误：退出回调不再从 daemon 线程调用 `hide()/DestroyWindow`，目标单测覆盖此约束。
- [x] app.log 末尾有正常的 "镜合 退出" 日志：`main()` finally 中在 `_force_exit()` 前显式调用 `shutdown(config)`，保留退出日志写入。

## 3. 测试结果

### 目标单测

```powershell
python -m pytest tests/unit/test_main.py tests/unit/test_tray_app.py -q
```

完整输出：

```text
.........................................                                [100%]
41 passed in 1.09s
```

### 单元回归

```powershell
python -m pytest tests/unit -q
```

完整输出：

```text
........................................................................ [ 17%]
........................................................................ [ 34%]
........................................................................ [ 52%]
........................................................................ [ 69%]
........................................................................ [ 86%]
......................................................                   [100%]
414 passed in 15.59s
```

### 单元 + exe 冒烟

```powershell
python -m pytest tests/unit tests/integration/test_exe_smoke.py -q
```

完整输出：

```text
........................................................................ [ 17%]
........................................................................ [ 34%]
........................................................................ [ 51%]
........................................................................ [ 68%]
........................................................................ [ 85%]
...........................................................              [100%]
419 passed in 22.28s
```

### 打包

```powershell
.\build_exe.bat
```

关键输出：

```text
[1/3] 清理旧构建...
[2/3] 开始打包...
UPX is available and will be used if enabled on build targets.
[3/3] 打包完成！
文件大小：16173061 字节
```

### warn 文件检查

```powershell
Select-String -Path "build\镜合\warn-镜合.txt" -Pattern "hidden import" -SimpleMatch
```

完整输出：无输出。

## 4. 关键决策实现说明

- `TrayApp._on_exit()`：菜单回调已经通过 `WM_RUN_MENU_CALLBACK` 回到主线程执行，因此退出菜单只调用 `self.icon.stop()` 设置 Win32 消息循环停止标记，不再从 daemon 线程调用 `TrayApp.stop()`。
- `TrayApp.run()`：`icon.run()` 自然退出后进入 `finally: self.stop()`，此时仍在创建托盘窗口的主线程，`icon.hide()` / `DestroyWindow` 在正确线程执行。
- `main()`：`os._exit(0)` 会跳过 atexit，所以去掉 `atexit.register(shutdown, config)`，改为在 finally 中显式调用 `shutdown(config)`，然后 `instance.release()`，最后 `_force_exit()`。
- `_force_exit()`：作为兜底直接调用 `os._exit(0)`，防止残留非 daemon 线程阻止进程退出。

## 5. 偏离任务卡的地方

- 无功能偏离。
- `needs_manual`：真实托盘右键退出、任务管理器 2 秒消失、再次双击无 Mutex 提示需要人工验收；自动化环境已验证新 exe 能启动和被测试清理，不等同于用户右键退出。

## 6. 自查清单

- [x] `src/main.py` 196 行、`src/gui/tray_app.py` 254 行，均 ≤ 300 行。
- [~] `tests/unit/test_tray_app.py` 495 行，超过 300 行为既有测试文件状态；本次未扩大测试结构，只替换退出语义断言。
- [x] 新增 `_force_exit()` 有类型注解和 docstring。
- [x] 未引入裸 `print()`。
- [x] 未吞异常；`_force_exit()` 明确是最终进程退出兜底。
- [x] 双地图已更新：`PROGRESS.md` 和 `docs/code-map.md`。

## 7. 已知问题与遗留

- 真实托盘右键退出流程仍需人工在桌面环境目视确认：进程 2 秒内消失、再次双击不再提示已有实例、app.log 末尾存在退出日志且无 DestroyWindow 拒绝访问。
- `tests/unit/test_tray_app.py` 超过 300 行属于既有测试债务，建议后续单独拆分菜单测试和状态测试。

## 8. 提交清单

待审计通过后执行：

```powershell
git add src/gui/tray_app.py src/main.py tests/unit/test_main.py tests/unit/test_tray_app.py tasks/6.5-fix-exit-hang/self-check.md tasks/6.5-fix-exit-hang/status.md PROGRESS.md docs/code-map.md
git commit -m "fix tray exit process hang"
```
