# 🧭 AI 自动化开发与多角色协同系列：选型与协同指南

为方便开发者快速选择最适合自己项目的 AI 协作工具，本矩阵提供了从「标准规范」到「全自动 CLI」的完整分层：

```mermaid
graph TD
    A[选择适合你的 AI 开发工具] --> B{你的使用场景}
    
    B -->|需要开箱即用、全自动调度多模型 CLI| C[three-role-orchestrator]
    B -->|已有项目需要快速植入自动化开发和自愈| D[automation]
    B -->|需要一套完整的多角色开发团队标准规范与总线| E[workflow]
    B -->|需要在 Cursor / Kiro 中配置高效的防幻觉提示词规则| F[Agents.md / RulsForMe]
```

---

## 🔍 各仓库分工与定位对比

| 仓库名称 | 定位 | 技术形态 | 最佳应用场景 | 关系说明 |
| :--- | :--- | :--- | :--- | :--- |
| **`three-role-orchestrator`** | **多 Agent 全自动编排引擎** | PowerShell CLI | 需要自动调用 Claude Opus 4.6 (规划师)、GPT 5.5 / Codex (执行者)、GLM 5.1 / CodeBuddy (审计员) 协同开发大型项目。 | 独立运行的顶层编排客户端。 |
| **`automation`** | **嵌入式 AI 自动化模块** | 脚本集 / 状态机 | 直接将 `automation/` 文件夹拷入任意已有项目根目录，立刻获得 Watchdog 看门狗与 IDE Hook 闭环能力。 | 模块化、即拷即用的轻量内核。 |
| **`workflow`** | **通用多角色开发规范 V6.0** | SOP / 规范模版 / 批处理 | 团队研发标准化建设，定义文件驱动通信、原子重命名防并发冲突与 3 次驳回熔断机制。 | 底层方法论与初始化脚手架。 |
| **`RulsForMe`** | **AI 辅助编程分层规则方法论** | 规则文档体系 | 配置 Cursor / Kiro / Claude Code，实现按需加载规则，极致节省 Token。 | 规则编写的理论与实践指南。 |
| **`Agents.md`** | **通用 Agent 行为指令模版** | `AGENTS.md` 文件 | 作为任意新项目根目录下的首要 AI 指令，结合 Karpathy 理念与第一性原理。 | 基础通用 System Prompt 模版。 |
| **`human_workflow`** | **历史人机协同配置参考** | 配置与归档 | 了解早期 Kiro 协同机制与工作流演进历史。 | 历史参考归档。 |
