# BUG修复卡：BUG-003 EXE启动后main立即退出，无GUI窗口

## 1 问题描述
EXE启动后日志显示所有初始化步骤正常完成，但main()在"应用就绪"后直接返回，未启动GUI主循环，无窗口出现。

## 2 根因定位
- 可疑文件：`src/app_entry_main.py`
- 可疑函数：`main()`
- 推测原因：`main()`在配置/日志初始化完成后直接结束，缺少对UI主窗口的import和mainloop启动调用。

## 3 修复方案
- 改什么：`src/app_entry_main.py` 的 `main()` 函数末尾
- 怎么改：在"应用就绪"日志之后，import `src.ui.main_window.MainWindow`，创建 `tk.Tk()` 根窗口，实例化 `MainWindow(root)`，调用 `root.mainloop()` 阻塞运行。将 `_write_startup_log(log_path, "main退出")` 移到 mainloop 返回之后。

## 4 验收标准
- [ ] 按复现步骤操作不再立即退出，主窗口正常显示
- [ ] 相关单元测试通过
- [ ] 无回归（现有测试全绿）

## 5 约束
- 只改 `src/app_entry_main.py`
- 不重构不扩展
- 不改接口签名
