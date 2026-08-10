# 阶段四：系统集成

> 4 个步骤，目标：把程序整合进 Windows 系统环境——开机自启、托盘气泡通知、移动设备监控、文件锁定重试。

---

## 步骤 4.1 — 开机自启（注册表）

### ① 目标
通过写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 注册表项实现开机自启，可由 GUI 切换。

### ② 前置依赖
1.5（main 入口已支持 `--silent` 参数）。

### ③ 产出物

`src/startup.py`：

```python
APP_NAME = "镜合"
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"

def is_enabled() -> bool:
    """读注册表判断是否已设置开机自启"""

def enable(exe_path: Path | None = None) -> bool:
    """写入注册表。exe_path 为 None 时自动检测当前程序路径"""

def disable() -> bool:
    """从注册表删除"""

def get_current_exe_path() -> Path:
    """获取当前程序的真实 exe 路径（PyInstaller 打包后）"""

def is_path_outdated() -> bool:
    """判断注册表中记录的路径是否与当前 exe 路径一致（用户移动了 exe 后用）"""
```

### ④ 实现要点

**注册表操作**：
```python
import winreg

def enable(exe_path):
    cmd = f'"{exe_path}" --silent'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)

def is_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except FileNotFoundError:
        return False
```

**真实 exe 路径检测**：
```python
def get_current_exe_path():
    if getattr(sys, 'frozen', False):
        # PyInstaller 打包后
        return Path(sys.executable)
    else:
        # 开发模式：返回 python.exe + main.py
        return Path(sys.executable)  # 调试时不写自启
```

**`--silent` 参数处理**（在 main.py 中）：
- `--silent` → 跳过任何控制台输出，只走日志
- 不影响托盘图标显示
- 启动时 sleep 2 秒，等系统稳定（避免开机时多个软件竞争资源）

### ⑤ 验收标准
- [ ] `enable()` 后，注册表中存在 `镜合` 项，值为带 `--silent` 的命令行
- [ ] `disable()` 后，注册表项消失
- [ ] `is_enabled()` 准确反映当前状态
- [ ] 重启系统后程序自动启动，托盘出现，且不弹任何窗口
- [ ] 用户移动了 exe 后，`is_path_outdated()` 返回 True，下次配置变更时自动更新注册表
- [ ] 开发模式（未打包）下不写注册表，避免污染

### ⑥ 验证方法

```python
def test_enable_disable():
    enable(Path("C:/path/to/镜合.exe"))
    assert is_enabled()
    disable()
    assert not is_enabled()

# 手动测试
# 1. 通过托盘菜单勾选"开机自启"
# 2. 重启系统
# 3. 登录后等 30 秒，托盘出现镜合图标
# 4. 任务管理器 → 启动 → 看到"镜合"
```

### ⑦ 风险与注意
- `HKCU` 不需要管理员权限，符合"普通用户可装可用"的需求
- 路径中含中文（如 `C:\Users\张三\...\镜合.exe`）时，注册表值用 `REG_SZ` 即可，winreg 自动处理 Unicode
- 路径中含空格必须用双引号包围，否则 Windows 启动时会被截断
- 杀毒软件可能拦截写自启项，捕获异常后提示用户手动加白名单
- 不要写到 `HKLM`（需管理员权限，且影响所有用户）

---

## 步骤 4.2 — 托盘气泡通知

### ① 目标
异常或冲突时通过 Windows 系统通知（气泡）提醒用户，不阻塞同步流程。

### ② 前置依赖
3.1、3.3。

### ③ 产出物

`src/gui/tray.py`（扩展，加入通知方法）：

```python
class TrayIcon:
    def notify(self, title: str, message: str,
               icon_type: str = "info", timeout_seconds: int = 5) -> None:
        """显示气泡通知。icon_type: 'info' | 'warning' | 'error'"""
```

### ④ 实现要点

**Win32 API**：
```python
def notify(self, title, message, icon_type="info", timeout_seconds=5):
    icon_map = {
        'info': win32gui.NIIF_INFO,
        'warning': win32gui.NIIF_WARNING,
        'error': win32gui.NIIF_ERROR,
    }
    flags = (win32gui.NIF_ICON | win32gui.NIF_MESSAGE |
             win32gui.NIF_TIP | win32gui.NIF_INFO)
    nid = (
        self.hwnd, 0, flags, WM_TRAY, self._hicon,
        self._tooltip,
        message,                # szInfo
        timeout_seconds * 1000, # uTimeout (Windows 7+ 已忽略，但仍需传)
        title,                  # szInfoTitle
        icon_map.get(icon_type, win32gui.NIIF_INFO),
    )
    win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
```

**节流**：相同消息 60 秒内只通知一次（避免轰炸）

```python
class _NotifyThrottle:
    def __init__(self, window: int = 60):
        self._window = window
        self._last: dict[str, float] = {}
    def should_send(self, key: str) -> bool:
        now = time.time()
        last = self._last.get(key, 0)
        if now - last < self._window:
            return False
        self._last[key] = now
        return True
```

**典型触发场景**：
- 移动硬盘断开 → `notify("设备断开", "E:\\Backup 不可访问，已暂停同步", "warning")`
- 移动硬盘重连 → `notify("设备重连", "正在补齐差异...", "info")`
- 失败率超 5% → `notify("同步异常", "失败率较高，建议查看日志", "error")`
- 严重错误 → `notify("严重错误", "...", "error")`

### ⑤ 验收标准
- [ ] 调用 `notify()` 后右下角出现系统通知气泡
- [ ] 气泡标题、内容、图标类型正确
- [ ] 不同类型（info/warning/error）显示不同图标颜色
- [ ] 60 秒内同一消息只显示一次
- [ ] 通知不阻塞主线程
- [ ] Windows 11 通知中心也能查到历史

### ⑥ 验证方法

手动测试 `tests/manual/notify_smoke.py`：
```python
tray.notify("信息", "这是一条信息通知", "info")
time.sleep(2)
tray.notify("警告", "磁盘空间不足", "warning")
time.sleep(2)
tray.notify("错误", "同步失败", "error")
# 立即再发同一消息，应被节流跳过
tray.notify("信息", "这是一条信息通知", "info")
```

操作系统右下角应出现 3 个不同类型的气泡（第 4 次被节流）。

### ⑦ 风险与注意
- Windows 10/11 默认开启"专注助手"时通知会被吞掉，文档说明，让用户自己关
- 气泡内容不能太长（Windows 限制 256 字符），超过截断
- 用户关闭了"应用通知"权限时，notify 不报错但不显示，无法检测，仅记日志
- 大量通知同时触发时只会显示一个（系统行为），节流机制必须做

---

## 步骤 4.3 — 设备监控（移动硬盘）

### ① 目标
后台轮询同步路径的可访问性，检测到移动硬盘断开时暂停同步、重连时自动恢复。

### ② 前置依赖
2.9（manager 提供 pause_pair / restart_watcher）、4.2（通知）。

### ③ 产出物

`src/device_monitor.py`：

```python
class DeviceMonitor:
    def __init__(self, manager: SyncManager,
                 tray: TrayIcon,
                 interval: int = 5): ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
```

### ④ 实现要点

**轮询逻辑**：
```python
def _check_loop(self):
    while not self._stop:
        for pair in self.manager.get_pairs():
            old = self._states.get(pair.id, {'a': True, 'b': True})
            new = {
                'a': self._is_accessible(pair.folder_a),
                'b': self._is_accessible(pair.folder_b),
            }
            
            for side in ('a', 'b'):
                if old[side] and not new[side]:
                    self._on_disconnect(pair, side)
                if not old[side] and new[side]:
                    self._on_reconnect(pair, side)
            
            self._states[pair.id] = new
        time.sleep(self.interval)

def _is_accessible(self, path: Path) -> bool:
    try:
        return path.exists() and os.access(path, os.R_OK | os.W_OK)
    except OSError:
        return False
```

**断开处理**：
```python
def _on_disconnect(self, pair, side):
    # 1. 暂停该 pair 的同步
    self.manager.pause_pair(pair.id)
    # 2. 标记为"等待重连"
    self._pending_reconnect.add(pair.id)
    # 3. 通知用户
    folder = pair.folder_a if side == 'a' else pair.folder_b
    self.tray.notify(
        "设备断开",
        f"{folder} 不可访问，已暂停 {APP_NAME} 同步",
        "warning")
```

**重连处理**：
```python
def _on_reconnect(self, pair, side):
    # 1. 重启 watcher（旧 observer 已失效）
    self.manager.restart_watcher(pair.id)
    # 2. 触发全量比对补齐差异
    self.manager.trigger_manual_sync(pair.id)
    # 3. 恢复同步
    self.manager.resume_pair(pair.id)
    self._pending_reconnect.discard(pair.id)
    # 4. 通知
    self.tray.notify(
        "设备重连",
        f"正在补齐 {APP_NAME} 差异...",
        "info")
```

### ⑤ 验收标准
- [ ] 移动硬盘正常时，状态稳定不报警
- [ ] 拔出移动硬盘后 5 秒内检测到，托盘气泡通知
- [ ] 拔出后该 pair 的同步暂停，watcher 不报错
- [ ] 插回后 5 秒内检测到，重启 watcher
- [ ] 重连后自动触发全量比对，补齐差异
- [ ] 多 pair 场景下，仅断开的 pair 受影响，其他正常运行
- [ ] CPU 占用 < 1%（5 秒轮询）

### ⑥ 验证方法

手动测试（需要真实移动硬盘）：
1. 配置 pair：A=本地文件夹，B=移动硬盘文件夹
2. 程序运行中，A 端创建文件 → B 端同步成功
3. 拔出移动硬盘 → 5 秒内出现"设备断开"通知
4. 在 A 端创建另一文件（断开期间）
5. 插回移动硬盘 → 出现"设备重连"通知
6. 等几秒，B 端出现断开期间 A 创建的文件

### ⑦ 风险与注意
- `path.exists()` 在某些情况下会卡住（如网络盘超时），用 `concurrent.futures` 加 1 秒超时
- 频繁拔插的极端场景（< 1 秒）会触发多次断开/重连，加去抖（连续 2 次同状态才确认）
- 重连后立即全量比对会有性能影响（十万文件 5 分钟），可在 tooltip 显示进度
- 不要主动 mount/eject 设备，只做被动监控

---

## 步骤 4.4 — 重试队列（文件锁定）

### ① 目标
被占用的文件不阻塞其他文件同步，加入重试队列定时尝试，超时记日志放弃。

### ② 前置依赖
2.4（Syncer 报 PermissionError）、2.9（manager 集成）。

### ③ 产出物

`src/retry_queue.py`：

```python
@dataclass
class RetryItem:
    pair_id: str
    src: Path
    dst: Path
    operation: str  # 'copy' | 'delete' | 'rename'
    retry_count: int
    next_retry: float
    last_error: str

class RetryQueue:
    def __init__(self, syncer: Syncer,
                 max_retries: int = 30,
                 interval_seconds: int = 10): ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def add(self, pair_id: str, src: Path, dst: Path, operation: str, error: Exception) -> None: ...
    def remove(self, src: Path) -> None: ...
    def get_pending(self) -> list[RetryItem]: ...
```

### ④ 实现要点

**重试循环**：
```python
def _retry_loop(self):
    while not self._stop:
        now = time.time()
        with self._lock:
            ready = [item for item in self._items.values() if item.next_retry <= now]
        
        for item in ready:
            try:
                # 尝试以独占模式打开源文件，能打开说明已释放
                with open(item.src, 'rb'):
                    pass
                # 文件可读了，重新提交同步
                self._submit_sync(item)
                self._remove(item.src)
            except (PermissionError, OSError) as e:
                item.retry_count += 1
                item.last_error = str(e)
                if item.retry_count >= self.max_retries:
                    sync_logger.warning(
                        f"文件持续被占用，放弃同步：{item.src}（重试 {item.retry_count} 次）")
                    self._remove(item.src)
                else:
                    item.next_retry = now + self.interval_seconds
        
        time.sleep(1)
```

**与 SyncManager 集成**：
- worker 复制失败时检测异常类型，PermissionError → 调用 `retry_queue.add(...)`
- 重试成功时通过回调通知 manager 更新状态
- 同一文件已在重试队列时，新事件合并不重复入队

**默认参数**：
- `max_retries=30`、`interval_seconds=10` → 总重试 5 分钟
- 文件释放后用户保存触发新事件，watchdog 会主动同步，不依赖重试队列

### ⑤ 验收标准
- [ ] 被 Word 打开的 docx 文件，复制失败时进重试队列
- [ ] 队列中文件每 10 秒尝试一次
- [ ] 关闭 Word 后下一次重试成功，文件同步到 B 端
- [ ] 持续占用 5 分钟+ 后放弃，日志有 WARNING
- [ ] 期间其他文件同步不被阻塞
- [ ] 同一文件重复 add 不重复入队

### ⑥ 验证方法

手动测试：
1. 在 A 文件夹创建 `test.docx`
2. 用 Word 打开（独占锁定）
3. 在 Word 中"另存为" `test.docx`（触发修改事件）
4. 等 3 秒 → 同步失败进重试队列（看日志）
5. 关闭 Word → 等 10 秒 → 重试成功

或自动化测试：
```python
def test_retry_locked_file(tmp_path):
    rq = RetryQueue(...)
    rq.start()
    
    src = tmp_path / "x.bin"
    src.write_bytes(b"x" * 100)
    
    # 模拟占用：打开文件不关闭
    fp = open(src, 'rb')
    
    # 触发添加
    rq.add("p1", src, tmp_path / "dst" / "x.bin", "copy",
           PermissionError("locked"))
    
    time.sleep(15)
    
    # 释放占用
    fp.close()
    
    time.sleep(15)
    
    assert (tmp_path / "dst" / "x.bin").exists()
```

### ⑦ 风险与注意
- 检测文件可读用 `open(path, 'rb')` 后立刻关闭，不要持有时间过长
- 删除操作的重试（被占用文件无法删除）也走这个队列
- 程序退出时重试队列要持久化到 sync_state（避免重启丢失，下次启动从这里恢复）
- 重试线程是 daemon，但退出时要 flush 状态

---

## 阶段四完成标志

- [ ] 4 个步骤全部通过验收
- [ ] 开机自启可在系统启动时自动运行
- [ ] 移动硬盘场景能稳定断开/重连
- [ ] 文件锁定不影响其他文件同步
- [ ] 异常通知能及时反馈给用户
- [ ] code-map.md 更新：startup、device_monitor、retry_queue 三个模块已记录
- [ ] **M3 里程碑达成**：完整功能就绪，所有用户场景都能正常处理
