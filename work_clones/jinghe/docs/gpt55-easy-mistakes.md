# GPT-5.5 执行者易错点清单

> 创建时间：2026-05-19 09:30:31
> 用途：规划者给 GPT-5.5 写任务卡前的强制检查表
> 维护者：审计员（每次 REJECT 后追加新发现的坑）；规划者（写卡时核对此表）

---

## 使用方式

### 规划者
**每次给 GPT-5.5 写 task-card 前**，按本表逐项核对：
- 当前任务涉及哪几类易错点？→ 对应类别的"骨架代码模板"必须放进 task-card 第 4 节"关键设计决策"或追加第 4.1 节"易错点详解"
- 涉及的库 / API 在"领域专项"中是否有列出？→ 把对应的陷阱补到决策表"陷阱"列

### 审计员
**REJECT GPT-5.5 时**，如果错误属于"新模式"（本表未覆盖），在 audit.md 末尾标注 `?gpt55-mistakes`，并在本文件追加一条记录。

### GPT-5.5 自己
**不读本文件**（这是给规划者看的，避免 GPT-5.5 看了反而绕弯）。

---

## 通用易错点（所有任务都要核对）

### G1：异常处理两极化

| 错误 | 正确 |
|------|------|
| 裸 `except:`（吞 KeyboardInterrupt） | `except Exception:` |
| `except: pass` | 至少 `logger.exception(...)` 后才 pass |
| 整段函数包一个 try（粒度太粗，遮蔽真问题） | 只包可能失败的具体调用 |
| 异常吞了又不重 raise（应吞却没记日志） | 吞之前必须 `logger.exception(...)` |

**模板**：
```python
try:
    risky_call()
except SpecificError as e:
    logger.exception("操作 X 失败：%s", e)
    raise  # 或 return fallback_value
```

### G2：线程同步原语用错

| 场景 | 不要用 | 用 |
|------|--------|-----|
| 跨线程信号 | `self._stop = False`（普通 bool） | `threading.Event()` |
| 共享状态保护 | 只读取无锁（GIL 不保证） | `threading.Lock()` 或 `RLock()` |
| 函数内部递归调用同对象的锁 | `Lock` | `RLock`（可重入） |
| Timer 操作 | 直接 cancel 不加锁（多 Timer 替换有竞态） | 锁包住 cancel + 赋新 Timer |

### G3：资源生命周期管理

**所有需要清理的资源都按这个模板写**：
```python
def __init__(self):
    self._resource = None
    self._closed = False

def open(self):
    if self._resource is not None:
        return  # 幂等
    self._resource = create_resource()

def close(self):
    if self._closed:
        return  # 幂等
    if self._resource:
        try:
            self._resource.release()
        except Exception:
            logger.exception("释放资源失败")
        self._resource = None
    self._closed = True
```

清理顺序原则：**用户体感优先 → 底层资源在后**（如 GUI：先让窗口消失，再释放句柄）。

### G4：路径处理三原则

1. **类型**：函数签名用 `Path`，调用底层 OS API 用 `str(path)`（pywin32、ctypes 等不接受 Path）
2. **分隔符**：内部存储和比对用 `as_posix()`（统一 `/`）；调用 OS API 用原始 Path
3. **绝对路径**：长路径前缀 `\\?\` 必须配合绝对路径，先 `os.path.abspath`

### G5：测试用 sleep 不靠谱

| 不要写 | 写 |
|--------|-----|
| `time.sleep(2)` 死等 | `wait_until(predicate, timeout=5, interval=0.1)` 轮询 |
| 在测试间共享状态（全局变量、文件） | 每个测试独立 tmp_path |
| 不清理后台线程 | fixture 或 try/finally 兜底 stop/shutdown |

**wait_until 工具函数**（每个测试文件需要时复制）：
```python
def wait_until(predicate, timeout=5.0, interval=0.1):
    start = time.time()
    while time.time() - start < timeout:
        if predicate():
            return True
        time.sleep(interval)
    return False
```

### G6：dataclass 常见坑

| 错误 | 正确 |
|------|------|
| `list = []` 当默认值（共享！） | `list = field(default_factory=list)` |
| 想要 frozen 又要后续改字段 | 不能两全；想改用普通 dataclass |
| 想进 PriorityQueue 没加 `order=True` | `@dataclass(order=True)` 且无关字段加 `compare=False` |
| 字段 mutable + frozen 一起 | `frozen=True` 但字段是 list/dict → 用 `tuple` 或别 frozen |

### G7：JSON 中文支持

```python
# 写
json.dump(data, f, ensure_ascii=False, indent=2)
# 读
with open(path, encoding="utf-8") as f:
    json.load(f)
```

不写 `ensure_ascii=False` → 中文被转义；不指定 `encoding="utf-8"` → Windows 默认 GBK 出错。

### G8：原子写入

```python
tmp = path.with_suffix(path.suffix + ".tmp")
with open(tmp, "wb") as f:
    f.write(data)
    f.flush()
    os.fsync(f.fileno())
os.replace(tmp, path)
```

不能跳过 `flush + fsync`（断电丢数据）；不能用 `os.rename`（Windows 目标存在会报错）。

---

## 领域专项易错点

### W1：Win32 / pywin32

- `LoadImage` 必须传 `str(path)`，传 Path 报 TypeError
- `RegisterClass` 同进程同名第二次抛 error 1410，需 catch 后用类名当 atom
- `Shell_NotifyIcon` 的 NID 元组顺序：`(hwnd, id, flags, msg, hicon, tip)`
- 单击和双击：Win32 先发 `WM_LBUTTONUP` 再发 `WM_LBUTTONDBLCLK`，需要 Timer 推迟单击
- 自定义托盘消息：必须用 `WM_USER + N`（N >= 0）
- `WM_DESTROY` 内必须 `PostQuitMessage(0)`
- 异常退出（kill -9）会留幽灵图标
- ICO 必须是 16×16；`LoadImage` 失败要降级到 `LoadIcon(0, IDI_APPLICATION)`
- 占位 ICO：用 PowerShell 从 shell32.dll 提取，**不要**自己用 PIL 生成或改 .png 后缀

### W2：tkinter

- 必须 `if __name__ == "__main__"` 守护，否则 import 时弹窗
- 跨线程：tkinter 不是线程安全，worker 线程通过 `queue.Queue` 把请求发给主线程，主线程用 `root.after(100, poll)` 轮询
- 关闭窗口要绑定 `protocol("WM_DELETE_WINDOW", on_close)`，否则关闭按钮会留资源
- mainloop 是阻塞的，调用方要清楚谁是主线程

### W3：watchdog

- root 不支持 `\\?\` 前缀路径
- 大量并发变更（解压、复制目录）会拆成多个事件
- pause/resume 不要用 `Observer.unschedule_all()`（丢内部状态），用 handler 内 Event 检查
- stop 后必须 `observer.join(timeout)`

### W4：注册表 winreg

- 用 `winreg.HKEY_CURRENT_USER` 不要 `HKEY_LOCAL_MACHINE`（前者无需管理员）
- 写入路径：`SOFTWARE\Microsoft\Windows\CurrentVersion\Run`（开机自启）
- 必须 `winreg.CloseKey(key)`，用 `with` 语句更安全
- `SetValueEx` 的类型用 `winreg.REG_SZ`（字符串）；exe 路径要用 `"..."` 包住（含空格）

### W5：PyInstaller

- `--onefile` 模式 hidden import 必须显式声明（pywin32、watchdog 子模块）
- `_MEIPASS` 用于运行时定位资源：`getattr(sys, '_MEIPASS', os.path.dirname(__file__))`
- spec 文件中 `datas=[(src, dst)]` 拷贝静态资源（如 ICO）
- 控制台版 / 无窗口版 (`console=False`)：无窗口版接收不到 SIGINT

### W6：threading + asyncio 混用

- 本项目不混用，**全部用 threading**
- 不要在 callback 里 `asyncio.run`（会创建新事件循环，与已有冲突）

---

## 任务领域 → 易错点核对表

规划者写卡时按"任务涉及的领域"对照本表：

| 任务领域 | 必查易错点 |
|---------|-----------|
| 任何任务 | G1 G2 G3 G4 G5 |
| 数据持久化 | G7 G8 |
| dataclass 数据建模 | G6 |
| 托盘 / 系统托盘相关 | G1 G2 G3 W1 |
| tkinter 弹窗 | G1 G2 W2 |
| 文件监控 | G2 G3 W3 |
| 注册表操作 | G3 W4 |
| 打包 | W5 |
| 涉及多线程 | G2 |

---

## 任务卡格式要求（强制）

给 GPT-5.5 的 task-card 必须包含 **第 4.1 节"易错点详解"**，从本表中：

1. 按任务领域选出 3-6 个最相关的易错点
2. 每个给出**骨架代码**（不是完整实现，让 GPT-5.5 在骨架上补全）
3. 每段骨架后写 1-3 条"关键点"提示

骨架代码量参考：
- 简单任务（CRUD、配置）：2-3 个易错点 × 10-15 行骨架
- 中等任务（带状态机、并发）：4-5 个易错点 × 15-25 行骨架
- 复杂任务（GUI、多模块协作）：6+ 个易错点 × 25-40 行骨架

---

## 任务卡审查清单（规划者发卡前自查）

在 status.md 改 executing 之前，规划者**对照以下 6 条勾选**：

- [ ] 任务领域已查"领域 → 易错点核对表"
- [ ] 涉及的所有易错点编号在 task-card 第 4 节决策表"陷阱"列出现 OR 在 4.1 节展开
- [ ] 第 4.1 节"易错点详解"含至少 3 个骨架代码（GUI / 并发任务至少 5 个）
- [ ] 第 6 节"测试要点"含至少 1 个验证骨架行为的单元测试要点
- [ ] 接口契约的 docstring 标明所有 Raises（让 GPT-5.5 知道边界）
- [ ] 验收标准条目数 ≥ 15（GPT-5.5 倾向漏验收项，多列防止遗漏）

---

## 自演进规则

### 何时追加本文件

审计员 REJECT 时如果发现 GPT-5.5 错误**属于本表未覆盖的新模式**：

1. 在 audit.md 末尾追加：`?gpt55-mistakes：发现新易错点 - {简述}`
2. 切换到规划者角色或由规划者下次唤醒时，把新坑追加到本文件对应分类
3. 在本文件末尾"修订记录"加一行

### 如何追加

- **通用类型新坑** → 追加到 G 段（编号递增 G9、G10...）
- **特定库 / API 新坑** → 追加到 W 段（W7、W8...）
- 每条新坑必须给：错误示例 + 正确示例 + 一句话说明

---

## 修订记录

| 时间 | 修改 | 触发原因 |
|------|------|---------|
| 2026-05-19 09:30:31 | 初版创建（G1-G8 + W1-W6） | 步骤 3.1 起对 GPT-5.5 详尽风格的总结 |
