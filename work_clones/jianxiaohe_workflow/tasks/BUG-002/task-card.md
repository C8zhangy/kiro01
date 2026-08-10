# BUG修复卡：BUG-002 EXE双击无任何反应（早期崩溃，try/except未触发）

## 1 问题描述
- 现象：EXE双击后无任何反应，BUG-001的try/except弹窗也未出现，程序在更早阶段崩溃
- 复现：双击 dist/监小盒.exe → 无界面、无弹窗、无进程
- 优先级：高

## 2 根因定位
- 可疑文件：`src/app_entry_main.py`
- 可疑函数：模块顶层 `if __name__ == "__main__"` 块及 `main()`
- 推测原因：崩溃发生在Python解释器初始化或import阶段，当前try/except包裹的是`main()`调用，但若import失败或PyInstaller解包异常，无任何诊断输出可供定位

## 3 修复方案
- 改什么：`src/app_entry_main.py` 的 `if __name__ == "__main__"` 块
- 怎么改：在最早期（try之前）用纯标准库写startup.log到`sys.executable`父目录，记录：1)解释器启动 2)各import结果 3)mutex状态 4)config加载 5)异常traceback。将main()内的import逐步移到有日志包裹的阶段，每步写入日志

## 4 验收标准
- [ ] 按复现步骤操作，exe同目录生成startup.log且含关键步骤记录
- [ ] 若仍崩溃，startup.log中可见具体失败点和traceback
- [ ] 正常启动时startup.log记录完整生命周期且无异常

## 5 约束
- 只改 `src/app_entry_main.py`
- 不重构不扩展
- 日志仅用标准库（os/sys/traceback/io），不依赖第三方库
