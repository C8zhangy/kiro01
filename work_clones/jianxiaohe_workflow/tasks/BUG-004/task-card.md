# BUG修复卡：BUG-004 程序运行缺乏完整操作日志，无法定位问题

## 1 问题描述
- 现象：程序运行过程中缺乏完整的操作日志，无法定位用户交互和程序逻辑问题
- 复现步骤：运行程序后执行各种操作，无法从日志中了解程序运行全貌
- 优先级：中

## 2 根因定位
- 可疑文件：src/ui/main_window.py、src/ui/panel_classify.py、src/ui/panel_sample_intake.py、src/ui/tray_icon.py、src/ui/first_run_guide.py
- 可疑函数：各按钮回调、菜单回调、事件处理器入口、messagebox调用点
- 推测原因：UI层和业务关键路径未调用 LOGGER 记录操作，try/except 未记录完整 traceback

## 3 修复方案
- 改什么：src/ui/ 下所有窗口模块，补充日志调用
- 怎么改：
  1. 每个UI模块顶部获取 LOGGER = logging.getLogger(__name__)
  2. 所有按钮/菜单回调入口加 LOGGER.info("用户点击[XXX]按钮")
  3. 所有 messagebox/弹窗调用前加 LOGGER.info("弹窗[类型]：内容")
  4. 状态变化处加 LOGGER.info("状态：A→B")
  5. 所有 try/except 中加 LOGGER.exception() 记录完整 traceback
  6. 使用已有 logging_center 异步队列机制，无需新建基础设施

## 4 验收标准
- [ ] 按复现步骤操作，日志文件中可见完整的UI交互、弹窗、状态变化、异常记录
- [ ] 相关单元测试通过
- [ ] 无回归（现有测试全绿）

## 5 约束
- 只改必要文件（src/ui/ 下模块）
- 不重构不扩展
- 不改接口签名
