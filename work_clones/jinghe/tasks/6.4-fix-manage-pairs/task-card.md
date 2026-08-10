# 6.4-fix — "管理文件夹对" 菜单点击无反应

> 创建时间：2026-05-20 15:50:23
> 最后更新：2026-05-21 08:18:25
> 角色：执行者（Bug Hunter 诊断 + 单文件 patch）
> 优先级：紧急（用户可见 BUG）
> REJECT 累计：3（前 4 轮均围着线程模型修复，未触及真正根因）
> 本轮状态：done（已通过用户人工验收）

## 问题现象

点击托盘右键菜单 → "同步文件夹对" → "管理文件夹对..." → 无任何可见反应。
"排除规则" → "编辑排除规则..." 同症。

## 真实根因（2026-05-21 08 时段，反向复核 + 诊断日志确认）

`FolderPairDialog._open_in_tk_thread` 和 `ExcludeRulesDialog._open_in_tk_thread` 都调用了：

```python
self._window.transient(root)
```

而这里的 `root` 是 `TkHost._run` 里被 `self._root.withdraw()` 隐藏的根窗口。Tk/WM 的行为：**当 transient master 处于 withdrawn 状态时，Toplevel 子窗口被强制保持 withdrawn**，后续的 `deiconify`、`geometry`、`lift`、`-topmost` 全部被 Tk 内部忽略。

诊断日志（dev 复现，2026-05-21 07:53:40）直接证据：

```
viewable=0 mapped=0 state=withdrawn geom=1x1+0+0  parent_state=withdrawn
late viewable=0 mapped=0 state=withdrawn geom=1x1+0+0
强制移动到 +200+200 后 geom=1x1+0+0 viewable=0
```

修复后（2026-05-21 08:03:01）：

```
viewable=1 mapped=1 state=normal geom=500x350+104+104  parent_state=withdrawn
```

## 为什么前 4 轮没修好

四轮迭代全部围绕「如何把 dialog 调度到正确线程」打转：daemon 线程、独立 Tk 实例、TkHost 持久化、_on_confirm/on_close 回调链。从未怀疑过 `transient(root)` 这一行——它在常规 Tk 场景下是惯用模式（绑定子窗口到父窗口），但在「TkHost root 始终 withdrawn」的架构下就是隐形毒药。

## 本轮修复

### 修改

| 文件 | 改动 |
|------|------|
| `src/gui/dialogs.py` `FolderPairDialog._open_in_tk_thread` | 删除 `self._window.transient(root)`，加注释说明原因 |
| `src/gui/exclude_dialog.py` `ExcludeRulesDialog._open_in_tk_thread` | 同上 |
| `src/gui/dialogs.py` | 顺手清理 `_close_and_notify` 重复定义（之前文件里就有重复，本次合并为一个） |

### 新增回归测试

| 文件 | 测试 |
|------|------|
| `tests/unit/test_folder_pair_dialog.py` | `test_show_does_not_call_transient_on_withdrawn_root` 断言 `top.transient_parent is None` |
| `tests/unit/test_exclude_dialog.py` | 同名测试 |

测试结果：417 passed（旧 415 + 新 2 条）。

## 验收

| 项 | 结果 |
|---|---|
| 弹窗 1 秒内出现可操作 | ✅（用户人工确认 2026-05-21 08:03 / 08:04） |
| 弹窗可操作（编辑排除规则实际写入 7 条） | ✅（业务日志「排除规则已更新：7 条」） |
| 关闭后菜单刷新 | ✅（`_rebuild_menu` 通过 `post_callback` 派发到主线程） |
| app.log 无 ERROR | ✅ |

## 受影响文件清单（最终）

| 文件 | 改动类型 |
|------|----------|
| `src/gui/dialogs.py` | 删 transient + 合并重复 _close_and_notify |
| `src/gui/exclude_dialog.py` | 删 transient |
| `tests/unit/test_folder_pair_dialog.py` | 加回归测试 |
| `tests/unit/test_exclude_dialog.py` | 加回归测试 |

## 经验教训

- 当架构里有"故意隐藏的根窗口"（如 TkHost），所有以该 root 为 master 的 Tk API 都要重新审计：`transient` / `wm_attributes("-toolwindow")` / `protocol("WM_TAKE_FOCUS")` 都可能引入隐形耦合。
- BUG 修了一次没好就该升级诊断深度（按 bug-first-protocol §4），但前 4 轮持续在线程模型层面打补丁，没回到"窗口为什么不可见"的最直接证据采集。本轮通过 `winfo_viewable/wm_state/winfo_geometry` 三件套直接采证才一击命中。
- 反向复核（最小复现脚本）非常有效：脚本能弹但实际程序不能，差异立刻锁定在「集成层用了 transient，脚本没用」。


