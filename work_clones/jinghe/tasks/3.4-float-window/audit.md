# 审计报告：3.4 动效悬浮窗

> 审计员：auditor-window
> 审计时间：2026-05-19 10:58:51
> 任务卡版本：3.4-v1
> 结论：**PASS**

## 1. 验收标准逐条验证

| # | 标准 | 结果 | 备注 |
|---|------|------|------|
| 1 | `src/gui/float_window.py` 存在，含 StatsSnapshot + FloatWindow（4 公共方法） | ✅ | `__init__/run_threaded/close/is_alive` |
| 2 | 模块级常量全部定义 | ✅ | STATE_*, WINDOW_W/H, ANIM_INTERVAL_MS, STATS_INTERVAL_MS, ALPHA, TEXT_FONT, MARGIN_RIGHT/BOTTOM |
| 3 | `tray_app.py` 增补 `get_current_state()` | ✅ | L104-110 |
| 4 | FloatWindow 不持有 manager | ✅ | 通过 state_provider/stats_provider 回调 |
| 5 | anim_dir 缺失抛 FileNotFoundError | ✅ | L246-247 |
| 6 | idle/ 缺帧抛 FileNotFoundError | ✅ | L249-252 |
| 7 | 其他状态缺失 → fallback + logger.warning | ✅ | L254-258 |
| 8 | run_threaded() 启动 daemon GUI 线程 | ✅ | L82-87 daemon=True |
| 9 | 重复 run_threaded() 不重复启动 | ✅ | L79-80 is_alive 检查 |
| 10 | is_alive() 正确判断 | ✅ | L99-110 winfo_exists + TclError 兜底 |
| 11 | close() 可从任意线程调用 | ✅ | L94-97 root.after(0, ...) |
| 12 | close() 幂等 | ✅ | L91 _closed 检查 |
| 13 | 窗口位置在屏幕右下角 | ✅ | L133-137 |
| 14 | 窗口尺寸 220×220 | ✅ | L137 |
| 15 | overrideredirect=True | ✅ | L130 |
| 16 | -topmost=True | ✅ | L131 |
| 17 | alpha 设置失败时降级 | ✅ | L152-155 try/except + warning |
| 18 | PhotoImage 引用保留在 self.frames | ✅ | L71, L162-170 |
| 19 | 动画用 after 调度，帧间隔 100ms | ✅ | L197 |
| 20 | 状态切换时 frame_idx 重置为 0 | ✅ | L188 |
| 21 | state_provider 抛异常 → 降级 idle | ✅ | L227-234 _safe_get_state |
| 22 | stats_provider 抛异常 → 显示占位符 | ✅ | L218-225 _stats_text |
| 23 | 文字格式正确 | ✅ | "今日同步：N 个\n上次：..." |
| 24 | 4 个状态的占位帧 | ✅ | 各 5 帧 PNG |
| 25 | requirements.txt 增补 Pillow | ✅ | Pillow>=10.0 + 其他 4 依赖 |
| 26 | 文件 ≤ 300 行 | ✅ | float_window.py 258 行, tray_app.py 219 行 |
| 27 | 方法 ≤ 50 行 | ✅ | |
| 28 | 无裸 print，无吞异常 | ✅ | AST 验证通过 |
| 29 | pytest 全绿 | ✅ | 15/15 + 66/66 回归 |

## 2. 关键设计决策验证

| 决策 | 实现 | 状态 |
|------|------|------|
| 独立 GUI 线程 + daemon=True | L82-87 | ✅ |
| state/stats 用 callback 注入 | __init__ 参数 | ✅ |
| PNG 加载用 Pillow | Image.open + ImageTk.PhotoImage | ✅ |
| 帧图片保留引用 | self.frames dict | ✅ |
| close 用 after(0, ...) 切线程 | L94-97 | ✅ |
| overrideredirect + topmost | L130-131 | ✅ |
| alpha 0.95 降级 | L152-155 | ✅ |
| 动画 after 调度不用 sleep | L197 | ✅ |
| 状态切换帧索引归零 | L188 | ✅ |
| 单帧状态兼容 | L193 % len(frames) | ✅ |
| stats_provider 异常降级 | L218-225 | ✅ |

## 3. 测试验证

| 维度 | 结果 |
|------|------|
| 3.4 单元测试 | 15/15 PASSED |
| 3.1+3.2+3.3+3.4 回归 | 66/66 PASSED |

## 4. 编码规范

| 检查项 | 结果 |
|--------|------|
| 裸 print | 无 ✅ |
| 吞异常 | 无 ✅ |
| 公共方法类型注解 | ✅ |
| 公共方法 docstring | ✅ |
| 函数行数 ≤ 50 | ✅ |

## 5. 范围控制

变更文件均在 self-check 声明范围内 ✅

## 6. 一般性问题（2 项，不阻塞）

- G1: `_try_set_window_attributes` L159 toolwindow 不支持用 `_log.exception`，应改 `_log.warning`（与 alpha 降级一致，非真正异常）
- G2: `_do_close` L242 destroy 抛 TclError 用 `_log.exception`，正常关闭场景不应记 exception 级别

## 7. 结论

**PASS** — 所有验收标准通过，关键设计决策全部正确落地，回归测试无损，编码规范合规。2 项日志级别一般性问题不阻塞。
