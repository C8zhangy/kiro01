# 6.5-fix — 退出后进程残留，无法再次启动

> 创建时间：2026-05-20 21:45:02
> 角色：规划者
> 优先级：紧急（用户可见 BUG）

## 问题现象

右键托盘 → 退出 → 托盘图标消失，但任务管理器中进程仍在运行。
再次双击 exe 时弹出"镜合已在运行中"提示（SingleInstance Mutex 未释放）。

## 根因分析

### 退出调用链

```
_on_exit()（通过 WM_RUN_MENU_CALLBACK 在主线程执行）
  → threading.Thread(target=self.stop, daemon=True).start()
    → daemon 线程中：
      → icon.stop()  ← 设置 _stop_flag（OK）
      → icon.hide()  ← 调用 DestroyWindow（失败："拒绝访问"）
                       因为窗口在主线程创建，不能从其他线程销毁
```

同时主线程：
```
icon.run() 的 PeekMessage 循环检测到 _stop_flag → 退出
→ TrayApp.run() finally → self.stop()（_stopped=True，直接返回）
→ main() finally → _shutdown_manager() → instance.release()
→ sys.exit(0)
```

**但 Python 进程不退出**——因为 `sys.exit()` 只是抛 `SystemExit`，Python 解释器会等待所有**非 daemon 线程**结束才真正退出。如果有非 daemon 线程卡住（或 Tkinter 内部创建了非 daemon 资源），进程就挂起。

### 具体残留线程可能来源

1. **`folder-pair-dialog` 线程**：虽然是 daemon=True，但 `tk.Tk()` 可能创建了非 daemon 的 Tcl 解释器线程
2. **`_on_exit` 的 daemon 线程**中 `icon.hide()` 的 `DestroyWindow` 失败后，窗口资源残留
3. **主线程退出后 `atexit` 执行 `shutdown(config)`（`config.save()`）正常**，但进程挂在 `threading._shutdown` 等待非 daemon 线程

### 最根本原因

**`_on_exit` 不应该在 daemon 线程中调用 `self.stop()`**。`stop()` 中的 `icon.hide()` 必须在创建窗口的线程（主线程）中执行。

## 修复方案

### 方案核心：`_on_exit` 改为直接调用 `icon.stop()`，让主线程自然退出

`_on_exit` 的回调已经在主线程中执行（通过 `WM_RUN_MENU_CALLBACK`），所以可以直接在回调中做以下操作：

1. 调用 `self.icon.stop()`（设置 `_stop_flag`，让 `run()` 循环退出）
2. 不在此回调中调用 `hide()` — 让 `TrayApp.run()` 的 `finally` 中的 `self.stop()` 来处理（此时仍在主线程）

### 修改文件清单

---

#### 文件 1：`src/gui/tray_app.py`

**改动：`_on_exit` 方法**

当前代码：
```python
def _on_exit(self) -> None:
    self._log.info("用户从菜单退出")
    threading.Thread(target=self.stop, name="tray-exit", daemon=True).start()
```

改为：
```python
def _on_exit(self) -> None:
    self._log.info("用户从菜单退出")
    self.icon.stop()
```

**原理**：`_on_exit` 通过 `WM_RUN_MENU_CALLBACK` 在主线程中执行。调用 `icon.stop()` 设置 `_stop_flag` → `icon.run()` 的 `while not self._stop_flag.is_set()` 循环在下一次迭代退出 → `TrayApp.run()` 的 `finally: self.stop()` 在主线程中执行完整清理（`hide()` + `DestroyWindow` 在主线程调用，不再 "拒绝访问"）。

---

#### 文件 2：`src/main.py`

**改动：在 `finally` 块末尾强制退出进程**

当前代码：
```python
    finally:
        _shutdown_manager(manager)
        instance.release()
```

改为：
```python
    finally:
        _shutdown_manager(manager)
        instance.release()
        _force_exit()
```

新增函数：
```python
def _force_exit() -> None:
    """强制终止进程，确保不被残留线程卡住。"""
    import os
    os._exit(0)
```

**原理**：`os._exit(0)` 直接终止进程，不等待非 daemon 线程，不运行 `finally` 块（但此时已在最后一个 `finally` 中）。这是兜底措施——正常情况下 `icon.stop()` + `manager.shutdown()` 已经清理干净，`os._exit` 确保即使有残留线程也能退出。

**注意**：`atexit.register(shutdown, config)` 在 `os._exit` 前不会被调用。需要把 `shutdown(config)` 移到 `_force_exit()` 之前显式调用：

```python
    finally:
        _shutdown_manager(manager)
        if config is not None:
            shutdown(config)
        instance.release()
        _force_exit()
```

同时去掉 `atexit.register(shutdown, config)` 改为显式调用（因为 `os._exit` 会跳过 atexit）。

---

#### 文件 3：`src/gui/tray_app.py`（补充）

**改动：`stop()` 方法中确保 `hide()` 在正确线程调用**

当前 `stop()` 被 `TrayApp.run()` 的 `finally` 调用（主线程），`hide()` 在主线程中执行，`DestroyWindow` 不再报错。无需改动——只要不从 daemon 线程调 `stop()` 就行。

---

## 修改总结

| # | 文件 | 改什么 |
|---|------|--------|
| 1 | `src/gui/tray_app.py` | `_on_exit` 去掉 daemon 线程，改为直接 `self.icon.stop()` |
| 2 | `src/main.py` | `finally` 末尾加 `os._exit(0)` 兜底；`shutdown(config)` 改为显式调用（去掉 atexit） |

## 验收标准

- [ ] 右键 → 退出后，任务管理器中进程 2 秒内消失
- [ ] 再次双击 exe 正常启动（无"已在运行"提示）
- [ ] app.log 中无 "DestroyWindow 失败: 拒绝访问" 错误
- [ ] app.log 末尾有正常的 "镜合 退出" 日志
