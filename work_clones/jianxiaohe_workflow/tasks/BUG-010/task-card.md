# BUG修复卡：BUG-010 点击[开始打标]无实际处理，仅输出桩日志

## 1 问题描述
- 现象：点击"分类打标"页面的[开始打标]按钮后，日志只显示"开始打标（桩）"，无实际打标处理，文件未被写入分类结果
- 复现：样本入库 → 切换分类打标 → 选择Excel → 点击[开始打标] → 无处理，进度不动
- 优先级：高（核心功能缺失）

## 2 根因定位
- 可疑文件：`src/ui/panel_classify.py`
- 可疑函数：`on_start()`
- 推测原因：`on_start()` 是桩函数（只记日志就返回），未对接已实现的 `TaskOrchestrator` + `run_classify_pipeline` 后端链路

## 3 修复方案
- 改什么：`src/ui/panel_classify.py` 的 `on_start()` 方法
- 怎么改：
  1. 读取 `self._selected_files`，打开 DB 连接
  2. 对每个文件调用 `sheet_identifier` → `column_identifier` → 提取行数据
  3. 通过 `TaskOrchestrator.submit_batch()` 启动后台线程执行 `run_classify_pipeline`
  4. 订阅 `ProgressBus` 事件，用 `root.after()` 回调更新进度条/日志
  5. 完成后调用 `write_sidecar_xlsx` 输出结果，激活"打开结果"按钮
  6. 取消按钮接入 `TaskOrchestrator.cancel()`

## 4 验收标准
- [ ] 按复现步骤操作，文件被写入分类结果（生成边车xlsx）
- [ ] 进度条与日志区实时更新
- [ ] 取消按钮可中止任务
- [ ] 相关单元测试通过
- [ ] 无回归（现有测试全绿）

## 5 约束
- 只改 `src/ui/panel_classify.py`
- 不重构不扩展
- 不改已有模块接口签名
