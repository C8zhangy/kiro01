# BUG修复卡：BUG-005 运行时日志未写入文件

## 1 问题描述
- 现象：程序运行后 data/00 运行日志/ 无任何运行时记录，只有 startup.log 有启动过程记录。用户操作均无日志输出到文件。
- 复现：启动→操作样本入库→触发弹窗→检查日志目录→无文件生成；startup.log 只记录到"应用就绪"。
- 优先级：高

## 2 根因定位
- 可疑文件：src/app_entry_main.py、src/bootstrap/logging_center.py
- 可疑函数：app_entry_main.main()、logging_center.init_logging()
- 推测原因：main() 中只调用 logging.basicConfig()（控制台输出），从未调用 init_logging() 挂载文件 handler，导致 UI 模块已有的 LOGGER 埋点全部丢失。

## 3 修复方案
- 改什么：src/app_entry_main.py 的 main() 函数
- 怎么改：在 config 加载成功之后、"应用就绪"日志之前，添加：
  ```python
  from bootstrap.logging_center import init_logging
  init_logging(data_dir=Path(config.app.data_dir), log_level=config.app.log_level)
  ```
  保留 startup.log 早期写入逻辑不动（它在 config 加载前工作）。

## 4 验收标准
- [ ] 按复现步骤操作后 data/00 运行日志/ 生成 System_Log_YYYYMMDD.txt
- [ ] 文件中包含用户操作记录（按钮点击、弹窗提示等）
- [ ] startup.log 仍正常记录启动过程
- [ ] 无回归（现有测试全绿）

## 5 约束
- 只改 src/app_entry_main.py
- 不重构不扩展
- 不改接口签名
