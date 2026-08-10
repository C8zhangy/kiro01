# GitHub Lists 重组任务 — CLI 可复用提示词

## 📋 任务描述
对 GitHub 用户 `mountopjh` 的 Star Lists 进行系统性重组。
**已完成**：14 个仓库的 README 推送、Topics/Description SEO 更新、Profile 主页创建。
**本任务**：重组 Lists（星标收藏夹），删除旧分类，建立 4 个新专业列表并归档所有仓库。

---

## 🌐 执行入口
打开浏览器，访问：https://github.com/mountopjh?tab=stars

---

## 🗑️ 第一步：删除 3 个旧 Lists
在页面左侧找到 Lists 区域，依次删除：
1. `01_工作`
2. `02_secend_Job`
3. `03_日常工具`

**操作方式**：点击对应 List 名称 → 点击右上角的 `Edit list` → 滚到底部点击 `Delete list` → 确认。

---

## ➕ 第二步：创建 4 个新 Lists
点击 Lists 区域右上角的 `Create list`，依次创建：

### List 1
- **Name**: `AI-Agents & Workflows`
- **Description**: `Multi-Agent Orchestration, Spec-Driven Development & Prompt Methodology`

### List 2
- **Name**: `FinTech & Flow Intelligence`
- **Description**: `Bank Statement Cleaning, Transaction Classification & Financial Audit Tools`

### List 3
- **Name**: `Desktop Tools & Portals`
- **Description**: `File Synchronization, Archival & Pure-Frontend Navigation Portals`

### List 4
- **Name**: `Coze Ecosystem & Quant`
- **Description**: `Coze Automation Workflows, Content Generation & Convertible Bond Trading`

---

## 📌 第三步：为每个 Star 仓库分配 List

**操作方式**：在 Stars 页面找到每个仓库，点击 `Starred` 按钮右侧的下拉箭头 `▾`，在弹出菜单中勾选对应 List。

### 🤖 List: `AI-Agents & Workflows`（9 个仓库）
| 仓库 | 操作入口 |
|:---|:---|
| mountopjh/three-role-orchestrator | https://github.com/mountopjh/three-role-orchestrator |
| mountopjh/automation | https://github.com/mountopjh/automation |
| mountopjh/workflow | https://github.com/mountopjh/workflow |
| mountopjh/Agents.md | https://github.com/mountopjh/Agents.md |
| mountopjh/RulsForMe | https://github.com/mountopjh/RulsForMe |
| mountopjh/human_workflow | https://github.com/mountopjh/human_workflow |
| multica-ai/andrej-karpathy-skills | https://github.com/multica-ai/andrej-karpathy-skills |
| github/spec-kit | https://github.com/github/spec-kit |
| Nagi-ovo/voyager | https://github.com/Nagi-ovo/voyager |

> ⚠️ 注意：`three-role-orchestrator` 和 `automation` 可能未在当前 Stars 列表中，需先点进仓库页面 Star 后再分配 List。

### 💼 List: `FinTech & Flow Intelligence`（5 个仓库）
| 仓库 | 操作入口 |
|:---|:---|
| mountopjh/jianxiaohe_workflow | https://github.com/mountopjh/jianxiaohe_workflow |
| mountopjh/jixiaohe2026 | https://github.com/mountopjh/jixiaohe2026 |
| mountopjh/WPS_jixiaohe | https://github.com/mountopjh/WPS_jixiaohe |
| mountopjh/CPBank-2026 | https://github.com/mountopjh/CPBank-2026 |
| CMTSA/fund-flow-analysis | https://github.com/CMTSA/fund-flow-analysis |

### 🛠️ List: `Desktop Tools & Portals`（3 个仓库）
| 仓库 | 操作入口 |
|:---|:---|
| mountopjh/jinghe | https://github.com/mountopjh/jinghe |
| mountopjh/wechat-file-sync | https://github.com/mountopjh/wechat-file-sync |
| mountopjh/Htmlbl | https://github.com/mountopjh/Htmlbl |

### ⚡ List: `Coze Ecosystem & Quant`（5 个仓库）
| 仓库 | 操作入口 |
|:---|:---|
| mountopjh/Kiro_kezhuanzhai | https://github.com/mountopjh/Kiro_kezhuanzhai |
| Hammer1/cozeworkflows | https://github.com/Hammer1/cozeworkflows |
| zprial/cozeworkflows | https://github.com/zprial/cozeworkflows |
| Narrator-AI/Narrator-AI-Master-Coze | https://github.com/Narrator-AI/Narrator-AI-Master-Coze |
| xdimtech/coze-workflow-example | https://github.com/xdimtech/coze-workflow-example |

---

## ✅ 第四步：验证
完成后访问 https://github.com/mountopjh?tab=stars，确认左侧 Lists 区域显示 4 个新列表，每个列表有正确的仓库数量：
- `AI-Agents & Workflows` → 9 个
- `FinTech & Flow Intelligence` → 5 个
- `Desktop Tools & Portals` → 3 个
- `Coze Ecosystem & Quant` → 5 个

---

## 🤖 Gemini CLI 调用指令（复制粘贴即用）

```
gemini -p "你是一个 GitHub 浏览器自动化助手。请完全按照以下步骤操作 GitHub 用户 mountopjh 的 Star Lists 重组任务：

1. 打开 https://github.com/mountopjh?tab=stars，确认已登录 GitHub。
2. 删除以下 3 个旧 Lists：01_工作、02_secend_Job、03_日常工具。
3. 创建 4 个新 Lists（名称和描述详见本文档第二步）。
4. 将 22 个仓库按照本文档第三步的分配表，各自分配到对应 List。
5. 最终访问 https://github.com/mountopjh?tab=stars 截图确认。

请阅读 g:\60 AllProgram\31_github_sort_mountop2020\GITHUB_LISTS_REORGANIZE_TASK.md 获取完整详情。"
```

---

*最后更新：2026-08-10*
