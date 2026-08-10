# 代码地图 — FileToFile 双向文件夹同步工具

> 最后更新：2026-05-22 09:22:57（BUG 修复：FloatWindow `_load_state_frames` 中 `ImageTk.PhotoImage` 加 `master=self.root`，避免图片绑定到 TkHost 的 Tk 实例导致跨 Tk 引用失效；受影响模块：float_window）

## 地图维护规则

本项目使用"双地图"保持协作上下文一致：

- `PROGRESS.md` 是进度地图，记录当前状态、最近更新、验证结果和下一步。
- `docs/code-map.md` 是代码地图，记录模块职责、数据流、接口和关键行为。

每次修复 BUG 必须同步更新双地图：`PROGRESS.md` 记录问题/根因/修复/验证，`docs/code-map.md` 记录受影响模块及修复后的行为约束。

## 数据流总览

```
文件夹A ──┐                              ┌── 文件夹A（已同步）
          ├→ watcher → manager(队列调度) →┤
文件夹B ──┘     ↑↓                        └── 文件夹B（已同步）
         conflict ← comparator → syncer
              ↑↓
             state（持久化）
```

## 模块职责表

| 模块 | 文件 | 职责 |
|------|------|------|
| config | src/config.py | TOML 配置加载、原子保存、点号路径访问、损坏恢复和变更监听 |
| core.loop_guard | src/core/loop_guard.py | 防止双向同步回环：LoopGuard（mark 标记目标路径、is_loop TTL 判定回声、normcase 标准化、resolve 降级、clear_expired 过期清理、Lock 线程安全） |
| core | src/core/ | 同步引擎核心模块包 |
| core.comparator | src/core/comparator.py | 文件元数据快照、基于 os.scandir 的递归文件夹扫描、快速/哈希比对与双向 diff 分类 |
| core.conflict | src/core/conflict.py | 冲突决议枚举、冲突上下文数据类、基于时间戳/回调策略的冲突决议器 |
| core.filter | src/core/filter.py | 基于 glob 文件模式和目录段模式判断文件是否应排除同步 |
| core.syncer | src/core/syncer.py | 单文件级复制、断点续传、元数据保留、符号链接复制、删除、重命名和目录管理执行器 |
| core.syncer_attrs | src/core/syncer_attrs.py | 同步执行器的 Windows 元数据复制辅助函数 |
| core.watcher | src/core/watcher.py | 基于 watchdog 的目录递归监控器，支持暂停/恢复、排除过滤、DebounceFilter 去抖合并与 EventBurstDetector 爆发检测 |
| state | src/state.py | 同步状态持久化管理器，单 JSON 原子写入、损坏自愈、节流异步保存与线程安全；**PairState 含 sync_mode 字段（auto/manual/disabled）**；`get_all_pairs()` 返回全量深拷贝；`_pair_from_dict` 自动迁移旧 `enabled` 字段为 sync_mode |
| manager | src/manager.py | 同步管理器调度核心：SyncPair/SyncTask/SyncStats 数据类 + SyncManager 生命周期管理（start/shutdown/recover/add_pair/remove_pair/pause/resume/manual_sync）；**SYNC_MODE_AUTO/MANUAL/DISABLED 常量定义同步对三档模式**；per-pair 方法：pause_pair/resume_pair/restart_watcher/trigger_manual_sync/**start_pair/stop_pair/set_sync_mode**；`start()` 调用 `_load_pairs_from_state()` 从 state.json 恢复持久化同步对（仅 auto 模式启动 watcher）；restart_watcher 含异常回退机制 |
| retry_queue | src/retry_queue.py | 文件锁定重试队列：RetryItem 数据类 + RetryQueue（on_retry_success 回调解耦、as_posix 去重、Event.wait(1) 循环、open(rb) 锁检测、max_retries 超时放弃、Lock 线程安全、daemon 线程） |
| manager_executor | src/manager_executor.py | 同步任务执行器：ManagerExecutor 处理单个同步任务（文件复制/删除/重命名/冲突解决/断点续传/in_progress 状态记录）；PermissionError 双路径接入 retry_queue（直接异常 + result.error） |
| manager_recovery | src/manager_recovery.py | 启动恢复逻辑：ManagerRecoveryMixin 含 recover（遍历 pair 三段恢复，**仅恢复 sync_mode="auto" 的对**）、_recover_in_progress（src/tmp 校验+续传/重头）、_recover_pending_failed（RetryQueue 重注入+state 清理）、_recover_offline_diff（后台 daemon Thread 全量比对+合集策略）、_enqueue_recovery_event（FileEvent 构造+source_side 推断）、_cleanup_tmp |
| manager_runtime | src/manager_runtime.py | 同步管理器运行时辅助：ManagerRuntimeMixin 提供调度循环（_dispatch_loop 包入 low_priority_context、60s clear_expired）、watcher 集成（callback is_loop 过滤）、_run_task（pause+mark(target_path) 双保险）、_calc_target_path 跨侧路径计算、首次同步、pair_id 生成等私有方法；_effective_workers 慢盘自适应并发 |
| gui | src/gui/ | 图形界面模块包 |
| gui.tk_host | src/gui/tk_host.py | 持久隐藏 Tk 根窗口宿主，在独立 daemon 线程运行 tk.Tk()+mainloop()；schedule(fn) 通过 after(0) 将任务投递到 Tk 线程执行，避免在 Win32 PeekMessage 主线程中创建 tk.Tk() 触发 DDE 死锁；stop() 销毁根窗口；_ready Event 等待初始化完成 |
| gui.tray | src/gui/tray.py | 基于 Shell_NotifyIcon 的系统托盘图标：TrayIcon 类支持单击/双击/右键回调、图标/tooltip 动态切换、set_menu 绑定右键菜单、LoadImage 降级、Timer 延迟单击/双击区分、线程安全 stop；右键菜单命令通过 WM_RUN_MENU_CALLBACK 队列延后到下一轮消息循环执行，避免 Tk 弹窗在 Win32 菜单 grab 中打开；post_callback(fn) 公共方法供任意线程将回调投递到主线程消息循环；notify() 气泡通知（10 元素 NID、title/message 截断、icon_type 映射、节流器集成、失败 reset key） |
| gui.notify_throttle | src/gui/notify_throttle.py | 通知节流器：NotifyThrottle 基于 key 的时间窗口节流（window_seconds 可配、threading.Lock 线程安全、should_send/reset 接口） |
| gui.tray_menu | src/gui/tray_menu.py | 托盘右键弹出菜单：MenuItem 数据类（7 字段含 submenu/radio/checked）、TrayMenu 类（动态构建 hmenu、AllowSetForegroundWindow+SetForegroundWindow、TrackPopupMenu+TPM_RETURNCMD、WM_NULL、DestroyMenu 资源清理、execute_callback=False 时只返回选中回调供 TrayIcon 延后执行、_safe_call 异常隔离、update_item 按 label 更新） |
| gui.tray_app | src/gui/tray_app.py | 托盘应用整合层：TrayApp 类整合 TrayIcon+状态轮询线程+完整右键菜单+悬浮窗；4 状态常量(IDLE/SYNCING/PAUSED/ERROR)；Event 替代 sleep 的 stop_flag；SyncStats 和用户暂停状态推导状态优先级(paused>error>syncing>idle)；ICO 缺失 fallback；parse_str 统一时间解析；get_current_state() 公共方法暴露状态；退出菜单回调只在主线程调用 `icon.stop()`，让 `TrayApp.run()` 的 finally 在主线程执行 `stop()`/`hide()`/`DestroyWindow`；**stop() 调用 _shutdown_shared_tk_host() 清理 TkHost** |
| gui.tray_app_menu | src/gui/tray_app_menu.py | 托盘完整菜单 mixin：构建状态/暂停恢复/手动同步/同步模式/冲突处理/删除策略/文件夹对/排除规则/开机自启/日志级别/打开日志和配置/退出菜单；回调写入 Config、调用 SyncManager、复用 startup；**文件夹对子菜单显示 `[自动/手动/停用]` 前缀标注当前 sync_mode**；管理文件夹对和排除规则弹窗调用非阻塞 show(on_close=...)，on_close 通过 icon.post_callback 将 _rebuild_menu 投递回主线程，维护菜单 checked/label 状态 |
| gui.dialog_threads | src/gui/dialog_threads.py | Tk 弹窗辅助：start_dialog_thread 保留为备用线程启动器；bring_window_to_front/set_temporarily_topmost 统一短暂置顶、deiconify、lift、focus_force，保证 grab 失败降级时仍可见 |
| gui.float_window | src/gui/float_window.py | 无边框悬浮窗：FloatWindow 类（独立 daemon GUI 线程+mainloop）、StatsSnapshot 数据类、Pillow 加载 PNG 帧动画（**`ImageTk.PhotoImage(image, master=self.root)` 显式绑定到本窗口 Tk 实例**，after 调度 10fps）、callback 解耦（state_provider/stats_provider）、close 通过 after(0) 切线程、overrideredirect+topmost+alpha 降级、帧索引状态切换归零、异常降级不崩溃 |
| gui.dialogs | src/gui/dialogs.py | 文件夹对管理弹窗：FolderPairDialog（show(on_close) 通过 _get_shared_tk_host().schedule() 在 TkHost 线程里创建 Toplevel；**不调用 transient(root)**；**四列布局：同步模式（🟢自动/🟡手动/⚫停用，点击循环切换并即时持久化）、操作（手动模式显示"▶ 开始"按钮即时启动同步）、A路径、B路径**；**tooltip 悬停显示完整路径**；停用行灰色显示(tag_configure)；grab_set 失败时降级为普通置前窗口）、validate_pair 静态方法、_DialogPair 内部数据类含 sync_mode 字段、_pending_add/remove/edit 暂存机制、新增对默认 sync_mode="manual"；导出 InitialSyncDialog/策略常量/ConflictDialog/make_conflict_callback/CONFLICT_TIMEOUT_S/ExcludeRulesDialog/PROTECTED_PATTERNS/DEFAULT_PATTERNS |
| gui.initial_sync_dialog | src/gui/initial_sync_dialog.py | 首次同步策略选择模态弹窗：InitialSyncDialog（grab_set+wait_window+返回策略）、STRATEGY_A_TO_B/B_TO_A/UNION 常量、CONFIRM_DELETE_THRESHOLD=100、daemon 后台预扫描线程、after(0) 切 GUI 线程、FolderScanner+scan_iter 流式统计、StringVar 默认 union、_confirm_delete 对称二次确认、_fmt_size 人类可读格式化 |
| gui.conflict_dialog | src/gui/conflict_dialog.py | 冲突选择弹窗+线程安全回调工厂：ConflictDialog（不用 wait_window/grab_set、result_queue.put 后 destroy、_resolved 防重入、_format_mtime 处理负值）、make_conflict_callback（Lock 排队+after(0) 切 GUI 线程+queue.get 超时 SKIP+TclError 兜底+apply_to_all 闭包缓存+reset_apply_to_all）、CONFLICT_TIMEOUT_S=1800.0 |
| gui.exclude_dialog | src/gui/exclude_dialog.py | 排除规则编辑弹窗：ExcludeRulesDialog（**show() 通过 _get_shared_tk_host().schedule() 在 TkHost 线程里创建 Toplevel**；**不调用 transient(root)**——同 FolderPairDialog 原因；grab_set 失败时降级为普通置前窗口）、PROTECTED_PATTERNS（*.镜合tmp 不可删）、DEFAULT_PATTERNS（7 条默认规则）、Listbox 单选+Scrollbar、simpledialog.askstring 添加、.lower() 不区分大小写重复检查、\x00+空白校验、_with_protected 确保保护项、恢复默认整体替换、config.set 自动传播到 watcher |
| logger | src/logger.py | 运行日志 app.log 与业务日志 sync.log 的双通道配置、轮转、格式化和控制台输出 |
| startup | src/startup.py | 开机自启管理（注册表 HKCU\Run）：is_enabled/enable/disable/get_current_exe_path/is_frozen/is_path_outdated 6 个公共函数；开发模式保护（非 frozen 不写注册表）；路径过期检测 |
| device_monitor | src/device_monitor.py | 移动设备可访问性监控器：DeviceMonitor 后台轮询同步路径（Event.wait 替代 sleep、ThreadPoolExecutor+1s futures 超时、per-pair-per-side 去抖 DEBOUNCE_COUNT=2）；断开时 pause_pair+notify(warning)；重连时 restart_watcher+trigger_manual_sync+resume_pair+notify(info)；_prune_removed_pairs 自动清理已删除 pair |
| main | src/main.py | 程序入口生命周期：参数解析、路径初始化、日志初始化、配置加载、信号处理和崩溃日志；退出 finally 中先关闭 SyncManager、显式 `shutdown(config)` 写退出日志、释放 SingleInstance Mutex，再 `_force_exit()` 兜底终止残留线程 |
| main package entry | src/__main__.py | 支持 `python -m src` 启动程序 |
| packaging.spec | 镜合.spec | PyInstaller onefile 打包配置：收集 pywin32/watchdog/tomli_w hiddenimports，排除大体积无关库，嵌入图标和 `version_info.txt`；通过 `SPECPATH/tools/upx` 更新 PyInstaller `CONF`，确保直接运行 spec 时项目内 UPX 生效 |
| packaging.build | build_exe.bat | 正式打包入口：检查 PyInstaller、清理 build/dist、执行 `pyinstaller 镜合.spec --noconfirm --clean`，输出 `dist/镜合.exe` 体积 |
| packaging.upx | tools/upx/upx.exe | 项目内 UPX 5.1.1 二进制，供 PyInstaller 压缩收集到 onefile 包内的 pyd/dll，避免依赖全局 PATH |
| utils.system | src/utils/system.py | Windows IO 优先级与慢盘检测：set_low_priority_io/restore_normal_priority（ctypes SetPriorityClass）、low_priority_context 上下文管理器（finally 恢复）、is_slow_disk（1KB 写+fsync 计时 >50ms 判慢、模块级 dict+Lock 缓存 5 分钟）、clear_slow_disk_cache |
| utils | src/utils/ | 通用工具模块包 |
| utils.paths | src/utils/paths.py | 应用数据目录、配置路径、日志路径、状态路径、Windows 长路径转换与路径标准化 |
| utils.timestamp | src/utils/timestamp.py | 项目统一时间戳生成、Unix 时间转换、文件名时间戳和标准时间字符串解析 |
| tests.unit | tests/unit/ | 单元测试目录 |
| tests.integration | tests/integration/ | 集成测试目录 |
| tests.cli_smoke | tests/integration/cli_smoke.py | CLI 端到端烟雾测试：14 项用例覆盖创建/修改/删除/重命名/嵌套目录/隐藏文件/大文件/中文/长路径/冲突/中断恢复/排除规则 |
| tests.exe_smoke | tests/integration/test_exe_smoke.py | 打包后 exe 冒烟测试：验证 `dist/镜合.exe` 存在、≤25MB、启动 5 秒不崩溃、版本信息正确；Windows 下用 `taskkill /T /F` 清理 onefile 进程树，避免测试后锁定 exe |

## 关键数据结构

（待开发后定义）

## 高频改动点

（待开发后标注）
