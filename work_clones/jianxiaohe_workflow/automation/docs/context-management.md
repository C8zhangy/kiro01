# 上下文管理策略 v2

> 核心目标：最小化每次 AI 调用的 token 消耗，消除不必要的读取

---

## 1. 总原则

```
编排器预提取 → 内联到 prompt → AI 不需要额外读文件
每次唤醒 = 新对话，零历史
信息传递 100% 靠文件系统
```

---

## 2. 编排器预提取（而非让 AI 自己读）

旧方案：prompt 传文件路径，AI 自己打开文件读取 → **浪费：AI 读整个文件但只用几行**

新方案：**编排器在 PowerShell 侧提取需要的片段，内联到 prompt**

| 内容 | 提取方式 | 节省 |
|------|---------|------|
| dev-steps 当前步骤 | `Extract-StepParagraph` 只取 `## 步骤 X.Y` 段落 | ~70% stage 文件体积 |
| code-map 依赖模块 | `Extract-CodeMapModules` 按依赖列表裁剪 | 随项目膨胀节省越多 |
| task-card 给审计员 | `Extract-TaskCardSections` 只取第 3+5 节 | ~50% task-card 体积 |
| audit 返工指令 | `Extract-AuditSection9` 只取第 9 节 | ~80% audit.md 体积 |

---

## 3. 各角色实际收到的内容

### 规划者 prompt 结构（~2-4k tokens）

```
角色指令（1行）
规则文件路径（让 AI 只读 quickref，~40行）
当前步骤需求（预提取，~30-50行）
code-map 全文（~50-150行，首步骤跳过）
输出指令（3行）
```

### 执行者 prompt 结构（~3-6k tokens）

```
角色指令（1行）
规则文件路径（让 AI 只读 quickref，~30行）
task-card 全文（~150行，执行者需要完整契约）
code-map 依赖模块摘要（预裁剪，~20-50行）
[返工时] audit 第9节修复指令（~10-30行）
输出指令（3行）
```

### 审计员 prompt 结构（~2-4k tokens）

```
角色指令（1行）
规则文件路径（让 AI 只读 quickref，~30行）
task-card 第3+5节（预提取，~60行）
self-check 全文（~20行）
变更文件路径列表（让 AI 按需读源码）
输出指令（3行）
```

---

## 4. AI 仍需自己读的文件（无法预提取）

| 角色 | 文件 | 原因 |
|------|------|------|
| 所有角色 | quickref.md | 格式规则，AI 需要完整理解 |
| 执行者 | 已有源码文件 | 需要读才能修改 |
| 审计员 | 变更的源码文件 | 需要逐行验证 |

**但 quickref 已从 ~80行精简到 ~40行（v2版），节省 ~50%。**

---

## 5. 不再需要的文件

| 文件 | 处置 | 原因 |
|------|------|------|
| planner-instructions.md | 保留但 AI 不读 | quickref 已含全部必要规则 |
| executor-instructions.md | 保留但 AI 不读 | 同上 |
| auditor-instructions.md | 保留但 AI 不读 | 同上 |
| workflow.md | 仅人类参考 | AI 从不需要了解完整工作流 |
| PROGRESS.md | 编排器管理，AI 不读 | 状态由 prompt 内联传递 |

---

## 6. 对话生命周期（不变）

| 事件 | 动作 |
|------|------|
| 调用任何角色 | 新对话 |
| REJECT 后返工 | 新对话（旧对话的错误思路不残留） |
| 请示/熔断 | 新对话 |

---

## 7. Turn 预算

| 角色 | 上限 | 超限处理 |
|------|------|---------|
| 规划者 | 8 | 强制输出 task-card |
| 执行者 | 20 | 强制输出 self-check + PARTIAL |
| 审计员 | 12 | 强制输出 audit.md |

---

## 8. Token 节省估算（22 步骤全流程）

假设：每步骤 1 次规划 + 1.3 次执行（含返工）+ 1.3 次审计

| 优化项 | 每次节省 | 22步骤总节省 |
|--------|---------|-------------|
| dev-steps 段落提取 vs 全文 | ~2k tokens | ~44k |
| code-map 裁剪 vs 全文 | ~1k tokens（后期） | ~15k |
| task-card 裁剪给审计员 | ~1.5k tokens | ~43k |
| audit 第9节 vs 全文 | ~2k tokens | ~18k |
| quickref 精简 50% | ~500 tokens | ~40k |
| 去掉 PROGRESS.md 读取 | ~500 tokens | ~40k |
| **合计** | | **~200k tokens** |

按 $15/M input tokens 估算：**节省约 $3**，更重要的是减少了上下文污染导致的返工次数。

---

## 9. 配置（config.json 中）

```json
"context_management": {
  "max_turns": { "planner": 8, "executor": 20, "auditor": 12 },
  "code_map_max_lines": 150,
  "prompt_budget_tokens": 2000,
  "reject_new_conversation": true,
  "partial_on_turn_limit": true,
  "inline_extraction": true,
  "auditor_task_card_sections": [3, 5],
  "executor_reads_full_task_card": true
}
```
