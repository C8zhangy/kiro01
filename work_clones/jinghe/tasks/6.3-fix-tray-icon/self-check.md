# 自检报告：6.3-fix 托盘图标不显示修复

> 执行者：Codex GPT-5
> 完成时间：2026-05-20 09:44:04
> 任务卡版本：6.3-fix-v1
> 测试状态：PASSED（单元回归 396/396）

## 1. 实现产物

- src/gui/tray.py（修改，300 行）：删除 ICON_SIZE；_load_icon 改用系统小图标尺寸；show() 在 NIM_ADD 后调用 _set_version()；run() 改用 PeekMessage + TranslateMessage + DispatchMessage。
- tests/unit/test_tray.py（修改，358 行）：同步新契约，覆盖动态图标尺寸、NIM_SETVERSION 成功/失败、PeekMessage 消息分发。
- tasks/6.3-fix-tray-icon/status.md（修改）：声明执行者身份。
- tasks/6.3-fix-tray-icon/self-check.md（新增）：本自检报告。

## 2. 验收清单逐条勾选

- ✓ `ICON_SIZE` 顶部常量已删除
- ✓ `_load_icon` 使用 `GetSystemMetrics(SM_CXSMICON)` 和 `SM_CYSMICON` 获取尺寸
- ✓ `_load_icon` 的 `LoadImage` 调用使用动态 cx/cy
- ✓ `show()` 中 `NIM_ADD` 成功后调用 `self._set_version()`
- ✓ `_set_version()` 方法存在，调用 `Shell_NotifyIcon(4, nid)`
- ✓ `_set_version()` 异常时仅 warning 日志不抛出
- ✓ `run()` 不再使用 `PumpWaitingMessages()`
- ✓ `run()` 使用 `PeekMessage(None, 0, 0, PM_REMOVE)` 获取消息
- ✓ `run()` 有消息时调用 `TranslateMessage` + `DispatchMessage`
- ✓ `run()` 无消息时 sleep(0.02)
- ✓ `run()` 仍检查 `self._stop_flag`
- ✓ `run()` 仍在 `not self._shown` 时 raise RuntimeError
- ✓ 文件 ≤ 300 行（src/gui/tray.py 为 300 行）
- ✓ 函数 ≤ 50 行
- ✓ 无裸 print
- ✓ 公共函数类型注解和 docstring 完整
- ✗ exe 打包后双击 → 系统托盘出现图标（3 秒内）：未做真实 GUI 双击验证，需人工复验
- ✗ 右键图标 → 弹出菜单：未做真实 GUI 右键验证，需人工复验
- ✓ 无 crash.log 新增内容（本轮未运行 GUI 进程，未产生 crash.log）

## 3. 测试结果

```text
> .venv\Scripts\python.exe -m pytest tests\unit\test_tray.py tests\unit\test_notify_throttle.py -q
.....................                                    [100%]
37 passed in 1.04s
Exception ignored in atexit callback <function cleanup_numbered_dir at 0x000001E22A716DE0>:
Traceback (most recent call last):
  File "G:\60 AllProgram\02 program\.venv\Lib\site-packages\_pytest\pathlib.py", line 374, in cleanup_numbered_dir
    cleanup_dead_symlinks(root)
  File "G:\60 AllProgram\02 program\.venv\Lib\site-packages\_pytest\pathlib.py", line 359, in cleanup_dead_symlinks
    if not left_dir.resolve().exists():
  File "C:\Users\Administrator\Miniconda3\Lib\pathlib\_abc.py", line 450, in exists
    self.stat(follow_symlinks=follow_symlinks)
  File "C:\Users\Administrator\Miniconda3\Lib\pathlib\_local.py", line 515, in stat
    return os.stat(self, follow_symlinks=follow_symlinks)
PermissionError: [WinError 5] 拒绝访问: 'C:\\Users\\Administrator\\AppData\\Local\\Temp\\pytest-of-Administrator\\pytest-current'

> .venv\Scripts\python.exe -m pytest tests\unit -q
........................................................................ [ 18%]
........................................................................ [ 36%]
........................................................................ [ 54%]
........................................................................ [ 72%]
........................................................................ [ 90%]
....................................                                     [100%]
396 passed in 15.45s
Exception ignored in atexit callback <function cleanup_numbered_dir at 0x000002D0BDDB6DE0>:
Traceback (most recent call last):
  File "G:\60 AllProgram\02 program\.venv\Lib\site-packages\_pytest\pathlib.py", line 374, in cleanup_numbered_dir
    cleanup_dead_symlinks(root)
  File "G:\60 AllProgram\02 program\.venv\Lib\site-packages\_pytest\pathlib.py", line 359, in cleanup_dead_symlinks
    if not left_dir.resolve().exists():
  File "C:\Users\Administrator\Miniconda3\Lib\pathlib\_abc.py", line 450, in exists
    self.stat(follow_symlinks=follow_symlinks)
  File "C:\Users\Administrator\Miniconda3\Lib\pathlib\_local.py", line 515, in stat
    return os.stat(self, follow_symlinks=follow_symlinks)
PermissionError: [WinError 5] 拒绝访问: 'C:\\Users\\Administrator\\AppData\\Local\\Temp\\pytest-of-Administrator\\pytest-current'
```

两个 pytest 命令退出码均为 0；末尾 PermissionError 是 pytest 清理 Windows 临时目录时的 atexit 异常，和前次自检记录一致，不影响测试通过状态。

## 4. 关键决策实现说明

- 动态图标尺寸：`TrayIcon._load_icon()` 每次加载前调用 `win32api.GetSystemMetrics(win32con.SM_CXSMICON/SM_CYSMICON)`，再把 cx/cy 传入 `win32gui.LoadImage()`。
- 通知图标版本：新增 `NIM_SETVERSION = 4` 和 `NOTIFYICON_VERSION_4 = 4`，`TrayIcon.show()` 在 `NIM_ADD` 成功后调用 `_set_version()`；本机 pywin32 的 NOTIFYICONDATA tuple 最多 10 项，版本号放在 `uTimeout/uVersion` 联合字段位置；该方法失败只 warning，不阻断托盘主流程。
- 消息循环：`TrayIcon.run()` 使用 `win32gui.PeekMessage(None, 0, 0, win32con.PM_REMOVE)` 获取当前线程全部消息；有消息时调用 `TranslateMessage` 和 `DispatchMessage`，无消息时 `sleep(0.02)`。

## 5. 偏离任务卡的地方

- needs_review：为验证新内部契约，同步修改了 `tests/unit/test_tray.py`。任务卡未显式要求改测试，但测试中仍引用旧 `ICON_SIZE` 和 `PumpWaitingMessages()`，不更新会保留过时契约。
- needs_review：任务卡 E2 示例写了 11 项 NID，但本机 pywin32 对 11 项 tuple 直接 TypeError；已改为 10 项 tuple，并把 `NOTIFYICON_VERSION_4` 放到 `uTimeout/uVersion` 联合字段位置。
- needs_review：未执行真实 exe 双击托盘验证和右键菜单人工验证。

## 6. 自查清单

- ✓ `src/gui/tray.py` 行数 300，未超过 300 行
- ✓ 新增/修改函数均未超过 50 行
- ✓ 公共接口签名未变
- ✓ 公共函数保留类型注解和 docstring
- ✓ 未新增裸 print
- ✓ 未新增外部依赖、配置项或模块
- ✓ 不需要更新 docs/code-map.md（未新增/删除/重命名模块，未改变模块职责或公共接口）

## 7. 已知问题与遗留

- 真实打包 exe 的托盘显示和右键菜单仍需人工复验。
- pytest 退出后的 Windows 临时目录清理 PermissionError 仍存在；测试进程退出码为 0，本任务未处理该历史环境问题。

## 8. 提交清单

审计通过后建议执行：

```cmd
git add src/gui/tray.py tests/unit/test_tray.py tasks/6.3-fix-tray-icon/status.md tasks/6.3-fix-tray-icon/self-check.md PROGRESS.md
git commit -m "fix tray icon registration"
```
