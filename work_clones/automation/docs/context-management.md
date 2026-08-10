# 上下文管理策略

> 核心目标：最小化每次 AI 调用的 token 消耗，消除不必要的读取

## 总原则

```
编排器预提取 → 内联到 prompt → AI 不需要额外读文件
每次唤醒 = 新对话，零历史
信息传递 100% 靠文件系统
```

## 编排器预提取内容

| 内容 | 提取方式 | 节省 |
|------|---------|------|
| dev-steps 当前步骤 | Extract-StepParagraph | ~70% |
| code-map 依赖模块 | Extract-CodeMapModules | 按需 |
| task-card 给审计员 | Extract-TaskCardSections 第3+5节 | ~50% |
| audit 返工指令 | Extract-AuditSection9 | ~80% |

## 各角色 prompt 结构

### 规划者（~2-4k tokens）
- 角色指令 + quickref 规则
- 当前步骤需求（预提取）
- code-map 索引（仅标题行）
- 输出指令

### 执行者（~3-6k tokens）
- 角色指令 + quickref 规则
- task-card 全文
- code-map 依赖模块摘要（预裁剪）
- [返工时] audit 第9节修复指令
- 输出指令

### 审计员（~2-4k tokens）
- 角色指令 + quickref 规则
- task-card 第3+5节（预提取）
- self-check 全文
- 输出指令

## Turn 预算

| 角色 | 上限 |
|------|------|
| 规划者 | 8 |
| 执行者 | 20 |
| 审计员 | 12 |
