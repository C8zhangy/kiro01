# kiro01 — GitHub 自动化管理与开源项目知识库

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Node.js](https://img.shields.io/badge/Node.js-%3E%3D16.0.0-green.svg)](https://nodejs.org/)
[![Python](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![GraphQL](https://img.shields.io/badge/API-GitHub%20GraphQL%20%26%20REST-e10098.svg)](https://docs.github.com/en/graphql)

`kiro01` 是一个集成了 **GitHub 个人主页与 Star 列表中枢管理**、**自动化元数据与 SEO 优化脚本** 以及 **AI Agent 与 Flow Intelligence 开源项目矩阵** 的综合性仓库。

---

## 目录
- [✨ 核心功能](#-核心功能)
- [📁 目录结构](#-目录结构)
- [⚡ 自动化脚本与使用说明](#-自动化脚本与使用说明)
- [🤖 收录项目矩阵 (work_clones)](#-收录项目矩阵-work_clones)
- [📄 配置文件与报告](#-配置文件与报告)
- [🤝 贡献与维护](#-贡献与维护)

---

## ✨ 核心功能

1. **GitHub Star Lists 自动化重组**：通过 GraphQL API 自动将点赞仓库分类归档至 4 大主题 List（`AI-Agents & Workflows`、`FinTech & Flow Intelligence`、`Desktop Tools & Portals`、`Coze Ecosystem & Quant`）。
2. **仓库 SEO 与元数据批量更新**：使用 GitHub REST API 批量更新所有仓库的 Description 和 Topics 标签。
3. **标准化 README 产出**：针对开源矩阵提供开箱即用的专业 README 模板库（`recommended_readmes/`）。
4. **本地仓库与多端工作流审计**：扫描、分析与整合 Multi-Agent 编排、流水线自动化及桌面工具源码。

---

## 📁 目录结构

```text
kiro01/
├── README.md                           # 本项目主文档
├── GITHUB_LISTS_REORGANIZE_TASK.md     # Star Lists 重组任务指南与 CLI 提示词
├── GITHUB_PROFILE_README.md            # GitHub Profile 个人主页展示模板
├── REPOS_OPTIMIZATION_CONFIG.json      # 14 个核心仓库的描述、Topics 及 List 映射配置
├── repos_full_analysis.json            # 仓库全量分析数据点 dumps
├── details_dump.json                   # GitHub API 查验数据点
│
├── 🛠️ 自动化脚本 (Scripts)
│   ├── update_github_metadata.js       # REST API 批量更新 Topics & Description
│   ├── reorganize_user_lists.js        # GraphQL API 批量移动 Star 仓库到 4 大 Lists
│   ├── scan_local_repos.js             # 本地 Git 仓库扫描工具
│   ├── inspect_repos.js / .py          # 仓库状态巡检与分析脚本
│   ├── populate_lists_graphql.js       # GraphQL Lists 填充验证
│   ├── test_graphql_lists.js           # GraphQL API 联通测试
│   ├── introspect_mutations.js         # GraphQL Schema Mutation 探针
│   └── introspect_input.js             # GraphQL Schema Input 探针
│
├── 📚 推荐 README 模板库 (recommended_readmes)
│   ├── Agents.md_README.md             # AI 编程准则与 Token 优化
│   ├── CPBank-2026_README.md           # 招行/对公流水清洗系统
│   ├── RulsForMe_README.md             # 分层规则方法论
│   └── ...                             # 其他 10+ 仓库 README 模板
│
└── 🤖 收录项目矩阵 (work_clones)
    ├── AI-Agents & Workflows/           # Multi-Agent 编排与 Prompt 规范
    ├── FinTech & Flow Intelligence/     # 银行流水清洗与财务审计
    ├── Desktop Tools & Portals/         # 微信文件同步与纯前端Portal
    └── Coze Ecosystem & Quant/          # 可转债量化与 Coze 自动化工作流
```

---

## ⚡ 自动化脚本与使用说明

### 前置条件
设置你的 GitHub Personal Access Token (`repo` 与 `read:user` 权限):

**Windows PowerShell:**
```powershell
$env:GITHUB_TOKEN="your_github_personal_access_token"
```

**Linux / macOS:**
```bash
export GITHUB_TOKEN="your_github_personal_access_token"
```

---

### 1. 批量更新仓库 Description 与 Topics
根据 `REPOS_OPTIMIZATION_CONFIG.json` 中的定义，自动更新仓库的 SEO 标签：

```bash
node update_github_metadata.js
```
*或传入 Token 参数：*
```bash
node update_github_metadata.js ghp_xxxxxxxxxxxxxxxxxxxx
```

---

### 2. 批量整理 GitHub Star Lists
将点赞仓库按定义分类归档到 4 个专业列表：

```bash
node reorganize_user_lists.js
```

---

### 3. 巡检与分析仓库
分析本地或远程仓库配置：

```bash
node inspect_repos.js
# 或
python inspect_repos.py
```

---

## 🤖 收录项目矩阵 (`work_clones`)

| 领域分类 | 项目名称 | 说明 |
| :--- | :--- | :--- |
| **AI-Agents & Workflows** | `three-role-orchestrator` | 规划者/执行者/审计员三角色并发编排引擎 |
| | `automation` | 自动化脚本与智能化工作流组件 |
| | `workflow` | 基于 Spec-Driven 开发的标准工作流 |
| | `Agents.md` | AI 编程 Agent 指令集中库 |
| | `RulsForMe` | 按需分层加载 Token 优化规则指南 |
| | `human_workflow` | 人机协同工作流规范 |
| **FinTech & Flow Intelligence** | `jixiaohe2026` | 监小盒 5.0 — 银行流水清洗与财务智能系统 |
| | `WPS_jixiaohe` | WPS 宏/VBA 智能流水处理模块 |
| | `CPBank-2026` | 招商银行/对公流水自动核对处理系统 |
| | `jianxiaohe_workflow` | 监小盒自动化处理工作流 |
| **Desktop Tools & Portals** | `jinghe` | 晶盒桌面轻量化工具与多端同步 |
| | `wechat-file-sync` | 微信接收文件定时归档与轻量化同步 |
| | `Htmlbl` | 纯前端门户导航与本地索引 |
| **Coze Ecosystem & Quant** | `Kiro_kezhuanzhai` | 可转债量化选债与 Coze 智能体协同 |

---

## 📄 配置文件与报告

- **`REPOS_OPTIMIZATION_CONFIG.json`**：收录了 14 个核心仓库的标准简介、关键词 Topics 列表及所属 Star List 分配。
- **`repos_full_analysis.json`**：包含了所有项目的完整分析元数据。
- **`GITHUB_LISTS_REORGANIZE_TASK.md`**：可用于 AI CLI（如 Gemini / Claude）进行浏览器自动化整理的任务说明书。

---

## 🤝 贡献与维护

若有新的工具、脚本或项目需要增补：
1. 更新 `REPOS_OPTIMIZATION_CONFIG.json` 里的仓库配置信息。
2. 在 `work_clones/` 中补充对应的模块。
3. 运行 `node update_github_metadata.js` 保持远程仓库与元数据最新。

*Last Updated: 2026-08*