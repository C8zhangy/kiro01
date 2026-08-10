# 📜 RulsForMe — AI 辅助开发分层规则体系方法论

<div align="center">

[![Methodology](https://img.shields.io/badge/Method-Hierarchical%20Rules-blue.svg)]()
[![Token-Saving](https://img.shields.io/badge/Optimization-Token%20Saving-brightgreen.svg)]()
[![Context-Window](https://img.shields.io/badge/Architecture-On--Demand%20Load-purple.svg)]()
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**按需分层加载 · 极致节省 Token · 消除模型幻觉 · 适用于全流派 AI 编程工具的规则架构指南**

</div>

---

## 💡 核心设计哲学

很多开发者将数千行的项目规范全量塞入 AI 的 Context Window，导致：
- 💸 **Token 消耗巨大，API 费用飙升**；
- 📉 **上下文过载引发「注意力分散」与关键规则遗忘**；
- ⚠️ **规则冲突导致 AI 逻辑混乱**。

**RulsForMe** 提出了**「分层按需触发（Hierarchical On-Demand Loading）」**的架构体系：

```
项目根/
├── 1. 全局规则 (始终加载, ≤50行)
│   ├── 第一性原理
│   ├── 沟通/输出风格
│   └── 按需加载索引表 (指导 AI 在什么场景读什么文件)
│
├── 2. 编码与结构规范 (仅在修改代码时加载)
│   ├── 单一职责与文件大小约束
│   ├── 变更分级 (Patch / Feature / Structural)
│   └── Bug 修复与回归测试 SOP
│
├── 3. 记忆与状态规则 (仅在整理记忆/写入进度时加载)
│   └── 项目文档 vs AI 运行态分流
│
└── 4. 业务/测试专项规则 (按模块触发)
```

---

## 🛠️ 如何搭建这套规则？

可以直接阅读本仓库中的 `RulsForMe.md` 完整设计稿，或按照以下结构在你的项目中快速落地：

1. **创建全局精简规则**：控制在 50 行以内，定义沟通风格与索引。
2. **拆分专项规则文件**：将 `coding_style.md`, `architecture.md`, `git_rules.md` 存入 `docs/rules/` 目录。
3. **在全局规则中建立路由映射**：告诉 AI：“当你需要重构时，读取 `docs/rules/architecture.md`；当你需要修复 Bug 时，读取 `docs/rules/debug_rules.md`”。

---

## 📄 License
MIT License © [mountopjh](https://github.com/mountopjh)
