# 自检报告：BUG-006 EXE打包后日志写入临时目录，退出即丢失
> 执行者：Codex | 时间：2026-05-24 10:33:36 | 任务卡版本：BUG-006-v1 | 测试：PASSED

1. 文件变更清单：路径 + 变更类型
- src/bootstrap/config_loader.py：修改，frozen 模式下使用 exe 同级目录作为配置根目录
- tasks/BUG-006/self-check.md：新增
- tasks/BUG-006/status.md：修改，状态置为 auditing
- tasks/BUG-006/status.json：修改，状态置为 AUDITING
2. 偏离声明：无
3. 已知问题：无
