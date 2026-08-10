# 镜合 — 开发进度看板

> 最后更新：2026-05-22 09:22:57
> 更新者：执行者（Opus 4.6）

## 当前状态：一句话总结

FloatWindow 动画 BUG 已修复（PhotoImage master 绑定错误）；同步模式功能完成。全量 unit 417 passed。

## 当前任务

| 项 | 值 |
|----|-----|
| 步骤编号 | 7.1-sync-mode |
| 步骤标题 | 文件夹对同步模式（自动/手动/停用）+ 持久化恢复 |
| 工作目录 | — |
| 当前角色 | 执行者（Opus 4.6） |
| 执行者 AI | Opus 4.6 |
| 状态 | done（代码完成，待人工验收） |
| REJECT 累计 | 0 |

**下一步具体操作**：人工验收：打开管理面板确认三档模式切换、tooltip、手动启动按钮、重启后记忆行为。

## 最近 5 次更新

| 时间 | 角色 | 动作 |
|------|------|------|
| 2026-05-22 09:22:57 | 执行者（Opus 4.6） | **BUG 修复**：FloatWindow 动画 `image "pyimage6" doesn't exist` 反复报错。根因：`ImageTk.PhotoImage` 未指定 master 绑定到 TkHost 的 Tk 而非 FloatWindow 的 Tk。修复：加 `master=self.root`。417 unit passed |
| 2026-05-22 09:10:26 | 执行者（Opus 4.6） | **7.1-sync-mode 新功能**：SyncPair 加 sync_mode 字段（auto/manual/disabled）；state.json 持久化+旧格式迁移；manager 启动时从 state 恢复对（仅 auto 启动 watcher）；面板改 4 列（模式/操作/A/B）+ tooltip + 灰色停用行；新增 start_pair/stop_pair/set_sync_mode API。417 unit passed |
| 2026-05-21 10:06:08 | 审计员（GPT-5.5 异源第二轮） | 6.4-fix v3.1 复审 PASS：B2 无 `except Exception: pass`；G1 `ExcludeRulesDialog.show(self) -> None`；G2 code-map 为 v3；B1 self-check §5 归属清晰；定点 2 passed，全量 417 passed |
| 2026-05-21 09:57:09 | 执行者（Opus 4.7） | **v3.1 返修**：按 GPT-5.5 v3 audit REJECT 处理 5 条建议。B2 两处吞异常改 `self._log.exception(...)`；G1 `ExcludeRulesDialog.show` 移除未用 `on_close` 参数；G2 code-map v2→v3；B1 self-check 逐文件归属。417 unit passed |
| 2026-05-21 09:42:51 | 审计员（GPT-5.5 异源） | 6.4-fix v3 审计 REJECT：根因成立、删 transient 方向正确；阻塞 B1 范围+B2 吞异常 |
| 2026-05-21 08:18:25 | Bug Hunter / 执行者（Opus 4.7） | **v3 真正根因**：`transient(withdrawn root)` 让 Toplevel 永远 withdrawn。删两处 `transient` + 2 回归 + 合并重复 `_close_and_notify`。dev 实测 viewable 0→1 |

---

## === 以下为详情区，按需读取 ===

## 整体进度

| 阶段 | 步骤数 | 完成 | 进行中 | 待办 |
|------|--------|------|--------|------|
| 一：基础设施 | 6 | 6 | 0 | 0 |
| 二：核心同步引擎 | 10 | 10 | 0 | 0 |
| 三：界面 | 8 | 8 | 0 | 0 |
| 四：系统集成 | 4 | 4 | 0 | 0 |
| 五：健壮性与性能 | 7 | 7 | 0 | 0 |
| 六：打包分发 | 3+fix×3 | 5(6.1+6.2+6.3-fix+6.4-fix+6.5-fix) | 0 | 0 |

## 技术债务

| ID | 来源 | 问题 | 修复时机 |
|----|------|------|---------|
| D1 | 1.3 审计 | `src/config.py` sys.path 操纵反模式 | v1.1 |
| D2 | 2.9 审计 | `manager_runtime.py` 直接访问 `state._pairs` | v1.1 |
| D3 | 2.9 审计 | `watcher.py` 硬编码 .venv workaround | v1.1 |
| D4 | 4.3 审计 | `device_monitor.py` RLock 应为 Lock | v1.1 |
| D5 | 6.4-fix 审计 | `tray_app_menu.py` 302 行超 300 惯例 2 行 | v1.1 |
| D6 | 6.5-fix 审计 | `test_tray_app.py` 495 行超 300 行惯例 | v1.1 |
| D7 | 6.4-fix v3.1 | `src/utils/system.py:172` `except Exception: pass`（临时文件清理吞异常） | v1.1 |
| D8 | 6.4-fix v3.1 | `src/main.py:160` `except Exception: pass`（MessageBoxW 兜底吞异常） | v1.1 |
| D11 | 7.1-sync-mode | `src/gui/dialogs.py` 496 行、`src/manager.py` 394 行超 300 行惯例 | v1.1 |
| D9 | 6.4-fix v3.1 | `dialogs.py` 374 行 / `test_folder_pair_dialog.py` 433 行 / `test_exclude_dialog.py` 372 行 超 300 行惯例 | v1.1 |
| D10 | 6.4-fix v3.1 | git 卫生：多个运行依赖文件未入版本控制（`src/gui/tk_host.py`、`dialog_threads.py`、`tray_app_menu.py`、`single_instance.py` 等）| 独立 git 卫生任务 |

## 结转验证项

| 来源 | 待验证项 | 验证时机 |
|------|---------|---------|
| 6.1 审计 | app.ico 仅 16×16，缺 32×32 | 下次打包前 |
| 6.2 审计 | 托盘图标目视正确、高DPI不模糊 | 人工验收 |
| 6.2-fix 审计 | exe 双击托盘出现、再次双击弹窗、原进程不受影响 | 人工验收 |
| 6.3-fix 审计 | exe 双击托盘出现图标(3s内)、右键菜单、无 crash.log | 人工验收 |
| 6.4-fix 审计（旧） | 管理文件夹对弹窗1s内出现+可操作、排除规则弹窗、app.log 无 ERROR | 人工验收 |
| 6.4-fix v3 异源审计 | GPT-5.5 审计 transient 删除是否引入退化（任务栏显示、关闭后菜单刷新、关闭对话框时 root 是否泄漏 grab） | 返修后复审 |
| 6.4-fix v3 exe 验证 | 重打包 exe 后两个弹窗仍可见可操作 | 人工验收 |
| 6.5-fix 审计 | 右键退出后进程2秒内消失、再次双击无"已在运行"提示 | 人工验收 |
| HEAD 既有失败 | `tests/integration/test_manager_basic.py::test_recover_requeues` 在本机失败（assert qsize==1，实际 0）；与 6.4-fix 无关，需独立 BUG 任务跟进 | 单独立任务卡 |

## 环境配置快照

Python: 3.11.x
依赖：requirements.txt（Pillow>=10.0, pywin32, watchdog, send2trash, tomli_w）
开发机：Windows
数据目录：%APPDATA%\镜合\
