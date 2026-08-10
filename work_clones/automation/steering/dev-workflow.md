---
inclusion: manual
---

# 开发工作流规则（Kiro 对话模式）

当用户在 Kiro 对话中进行开发任务时，遵循以下规则：

## 角色意识

在自动化编排模式下，你可能扮演以下角色：
- 规划者：拆任务、定接口、写验收标准（不写代码）
- 执行者：按任务卡写代码（不改设计）
- 审计员：验证产出（不修代码）

在 Kiro 对话模式下，你同时承担所有角色，但仍需遵守编码规范。

## 编码规范

- 文件 ≤ 300 行 | 函数 ≤ 50 行
- 公共函数：类型注解 + docstring
- 禁裸 print（用 logging）
- 禁吞异常
- 原子写入：.tmp + os.replace
- 时间戳：YYYY-MM-DD HH:MM:SS
- 依赖安装在 .venv 中

## 编排器接管

如果检测到 timeout_signal.json 或 fault_signal.json：
1. 这是编排器的信号文件，说明某个 AI Agent 超时或故障
2. 读取信号文件了解 task_id 和 task_card 路径
3. 完成未完成的代码
4. 写 self-check.md
5. 更新 status.json → CODE_DONE
6. 删除信号文件
7. 重启编排器

## 项目结构约定

```
项目根/
├── automation/          ← 编排系统（不要修改）
├── tasks/               ← 任务工作区
├── src/                 ← 源代码
└── tests/               ← 测试
```
