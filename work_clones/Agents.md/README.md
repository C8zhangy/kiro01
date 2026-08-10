# 🧠 Agents.md — 通用 AI 编程 Agent 核心行为准则模版

<div align="center">

[![Markdown](https://img.shields.io/badge/Markdown-Standard-blue.svg)]()
[![Karpathy-Inspired](https://img.shields.io/badge/Inspired%20by-Andrej%20Karpathy-orange.svg)]()
[![First-Principles](https://img.shields.io/badge/Method-First%20Principles-purple.svg)]()
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**结合 Karpathy 编码理念与第一性原理，消除 AI 幻觉、提升代码交付质量的顶级系统提示词与规则模版**

</div>

---

## 🎯 为什么需要 AGENTS.md？

在现代 AI 辅助开发中（如 Cursor, Claude Code, Codex, Kiro, CodeBuddy），如果缺乏顶层思维框架约束，AI 经常会：
- ❌ 盲目猜测需求，写出大量偏离目标的冗余代码；
- ❌ 头痛医头、脚痛医脚，治标不治本；
- ❌ 破坏已有代码结构与隐性约束。

**`AGENTS.md`** 融合了 Andrej Karpathy 提出的极简精准哲学与第一性原理，强制 AI 在写代码前：
1. **编码前深度思考 (Think Before Coding)**：必须先阐明关键假设，遇歧义主动提出权衡方案。
2. **第一性原理穿透 (First Principles)**：从真实目标和可验证验收标准出发，寻找最小化、根因级的最优解。
3. **保持全局一致性 (Consistency & Minimal Surface)**：严禁无意义的过度设计与格式破坏。

---

## 🚀 极速使用：如何将本规则应用到你的项目？

只需简单两步，即可让你的所有 AI 工具严格遵守本准则：

### 步骤 1：复制文件
将本仓库中的 `AGENTS.md` 复制到你任意项目的根目录下：
```
你的项目根目录/
├── AGENTS.md          ← 放置在此处
├── src/
└── ...
```

### 步骤 2：在不同 IDE / AI 工具中生效

| 工具 / IDE | 生效方式 |
| :--- | :--- |
| **Cursor** | 在 `.cursorrules` 中添加：`Read and strictly adhere to the guidelines in AGENTS.md` |
| **Claude Code** | 启动时通过全局引用，或将其内容作为系统提示词 |
| **Codex CLI / CodeBuddy** | 工具会自动优先扫描根目录下的 `AGENTS.md` 作为全局 System Instruction |
| **Kiro / Agent Orchestrators** | 编排器会自动将其注入到每个执行角色的上下文开头 |

---

## 📄 开源协议
MIT License © [mountopjh](https://github.com/mountopjh)
