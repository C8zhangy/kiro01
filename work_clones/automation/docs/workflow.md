# 三角色协作工作流（完整规范）

> 适用范围：任何 AI 多窗口协作的中大型开发项目

---

## 零、强制规则（最高优先级）

### 0.1 时间戳格式（无例外）

所有时间必须精确到秒，统一格式：`YYYY-MM-DD HH:MM:SS`

### 0.2 版本校验规则

- task-card.md 顶部标注 `任务卡版本：{step-id}-v{N}`
- self-check.md 必须声明基于哪个版本的 task-card
- 审计员第一步校验版本一致性，不一致直接 REJECT

---

## 一、三角色分工

| 角色 | 职责 | 不能做什么 |
|------|------|-----------|
| **规划者** | 拆任务、定接口、写验收标准 | 不写代码、不跑代码 |
| **执行者** | 严格按任务卡写代码和测试 | 不改设计决策、不放宽验收 |
| **审计员** | 独立验证产出是否满足任务卡 | 不写代码、不修代码 |

---

## 二、协作流程

```
规划者 → task-card.md → 执行者 → self-check.md + 代码 → 审计员
                                                          │
                                                   PASS / REJECT
                                                    ↓        ↓
                                                下一步    回退执行者
                                                         （最多3次）
```

---

## 三、产出规范

### task-card.md（规划者，6 章节）

1. 任务范围（≤10行）
2. 依赖检查（≤10行）
3. 接口契约（≤80行）
4. 关键设计决策（≤20行）
5. 验收标准（≤25行）
6. 测试要点（≤15行）

### self-check.md（执行者，3 章节，≤20行）

1. 文件变更清单
2. 偏离声明
3. 已知问题

### audit.md（审计员，9 章节）

1-6 验证维度 | 7 问题清单 | 8 结论 | 9 修复建议

---

## 四、状态流转

```
PENDING → PLANNING → PLAN_READY → CODING → CODE_DONE → REVIEWING
→ REVIEW_PASSED → DONE
→ REVIEW_REJECTED → FIXING → CODE_DONE（循环最多3次）
→ NEED_HUMAN（熔断）
```

---

## 五、退回 / 请示 / 熔断

| 场景 | 文件 | 触发条件 |
|------|------|---------|
| 退回 | handoff-back.md | 任务卡有硬伤 |
| 请示 | query.md | 需要决策不阻塞 |
| 熔断 | escalation.md | 连续 REJECT 3 次 |

---

## 六、文件组织

```
项目根/
├── automation/              ← 编排系统
├── tasks/
│   ├── {step-id}/           ← 当前任务工作区
│   │   ├── task-card.md
│   │   ├── self-check.md
│   │   ├── audit.md
│   │   └── status.json
│   └── archive/             ← 已完成阶段
└── src/                     ← 项目代码
```

---

## 七、归档

阶段所有步骤完成后：
1. 移动到 `tasks/archive/stage-{N}/`
2. 生成 `summary.md`
3. PROGRESS.md 折叠为一行

---

## 八、审计一票否决项

- 文件 > 300 行
- 函数 > 50 行
- 公共函数缺类型注解或 docstring
- 裸 print
- 吞异常
- 时间戳格式违规
- 接口签名与 task-card 不一致
- 范围越界
