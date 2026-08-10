# L3 编排器全流程（耗时：30分钟-2小时）

## 适用场景

- 根因完全不明确
- 涉及 4+ 个模块的交互问题
- 修复需要设计决策
- 需要完整审计记录

## 流程

```
① 发现 → ② 报告 → ③ 规划师定位 → ④ 执行者修复 → ⑤ 审计员验证 → ⑥ 关闭归档
                          ↑                                    │
                          └──── REJECT（最多3次）──────────────┘
```

## 启动命令

```powershell
.\automation\orchestrator.ps1 -BugId "BUG-011"
.\automation\orchestrator.ps1 -Mode bugfix              # 批量
.\automation\orchestrator.ps1 -BugId "BUG-011" -DryRun  # 试运行
```

## ② 报告 BUG（录入 tasks/bugs.md）

```markdown
## BUG-{NNN} [待修]
- 现象：（一句话）
- 复现步骤：
  1. 前置条件
  2. 操作
  3. 预期 vs 实际
- 优先级：高/中/低
- 严重度：Critical/Major/Minor/Trivial
- 已知线索：
  - 日志片段：
  - 可疑模块：
  - 触发条件：
```

## ③ 规划师输出 task-card.md（≤30行，5节）

1. 问题描述
2. 根因定位（文件+函数+原因）
3. 修复方案
4. 验收标准
5. 约束

## ④ 执行者输出 self-check.md（≤15行，3节）

1. 修改文件
2. 验证结果
3. 已知风险

## ⑤ 审计员检查

1. 修改是否与方案一致
2. 修复是否完整（根因消除，非绕过）
3. 是否引入新问题
4. 修改范围是否最小
5. 验收标准是否满足

## ⑥ 关闭归档

PASS 后自动：
1. bugs.md 状态改为 `[已修复]`
2. `tasks/BUG-{id}/` → `tasks/archive/bugfix/`
3. 更新 code-map.md
