# L3 编排器全流程（耗时：30分钟-2小时）

## 适用场景

- 根因完全不明确，需要系统性排查
- 涉及 4+ 个模块的交互问题
- 修复需要设计决策（选择哪种架构方案）
- 需要完整审计记录（团队协作/质量追溯）
- 不想亲自盯，让自动化跑完再 review

## 流程

```
① 发现 → ② 报告 → ③ 规划师定位 → ④ 执行者修复 → ⑤ 审计员验证 → ⑥ 关闭归档
                          ↑                                    │
                          └──── REJECT（最多3次）──────────────┘
```

## 启动命令

```powershell
# 单个 BUG
.\automation\bugfix-orchestrator.ps1 -BugId "BUG-011"

# 批量（所有 [待修]，按优先级排序）
.\automation\bugfix-orchestrator.ps1 -RunAll

# 试运行（只生成 prompt，不调用 AI）
.\automation\bugfix-orchestrator.ps1 -BugId "BUG-011" -DryRun

# 强制指定执行者
.\automation\bugfix-orchestrator.ps1 -BugId "BUG-011" -ForceExecutor kiro
```

---

## ② 报告 BUG（人工录入 bugs.md）

**质量门禁**：以下字段缺一不可，否则不进入自动化。

```markdown
## BUG-{NNN} [待修]
- 现象：（一句话，用户视角）
- 复现步骤：
  1. 前置条件
  2. 操作
  3. 预期 vs 实际
- 优先级：高/中/低
- 严重度：Critical/Major/Minor/Trivial
- 已知线索：
  - 日志片段：（关键几行）
  - 可疑模块：（猜测）
  - 触发条件：（总是 vs 偶发）
```

---

## ③ 规划师

> 详细 prompt 模板见 `templates-l3.md` 第1节。

**读取**（仅以下内容，不读其他）：
- `tasks/bugs.md` → 当前 BUG 条目（不读其他 BUG）
- `automation/docs/code-map.md` → **仅"模块职责表"段落**（用于定位可疑模块）
- 可疑模块的源码 → **只读推断出的1-3个文件**（不浏览无关模块）

**禁止读取**：dev-steps/、PRD、archive/、其他 BUG 条目、code-map 的数据结构/外部依赖段、无关模块源码

**定位方法**：
1. 从现象推断功能模块（查 code-map）
2. 从复现步骤推断执行路径
3. 从日志片段定位断点
4. 深入可疑模块源码确认根因

**输出** `tasks/BUG-{id}/task-card.md`（≤30行）：

```
# BUG修复卡：BUG-{id} {摘要}

## 1 问题描述
（复制 bugs.md）

## 2 根因定位
- 可疑文件：（1-3个）
- 可疑函数：
- 推测原因：（根因链）

## 3 修复方案
- 改什么：（文件+函数）
- 怎么改：（≤10行描述）

## 4 验收标准
- [ ] 复现步骤不再异常
- [ ] 相关测试通过
- [ ] 无回归

## 5 约束
- 只改必要文件
- 不重构不扩展
- 不改接口签名
```

---

## ④ 执行者

> 详细 prompt 模板见 `templates-l3.md` 第2节。

**读取**（仅以下内容）：
- `tasks/BUG-{id}/task-card.md` → **第2节（根因）+ 第3节（方案）+ 第5节（约束）**
- `automation/docs/code-map.md` → **仅 task-card 第2节提到的模块对应行**
- 返工时：`tasks/BUG-{id}/audit.md` → **仅修复指令段**

**禁止读取**：dev-steps/、PRD、bugs.md、archive/、code-map 其他模块、task-card 第1/4节

**执行规则**：
- 只改 task-card 第2节列出的文件
- 修完跑相关测试
- 不重构、不加功能、不改接口

**输出** `tasks/BUG-{id}/self-check.md`（≤15行）：

```
# 自检：BUG-{id}
> 执行者：{工具} | 时间：YYYY-MM-DD HH:MM:SS

## 1 修改文件
- path: 变更类型（原因）

## 2 验证
- 复现测试：PASS/FAIL
- 回归测试：PASS/FAIL

## 3 已知风险
无 / 描述
```

---

## ⑤ 审计员

> 详细 prompt 模板见 `templates-l3.md` 第3节。

**读取**（仅以下内容）：
- `tasks/BUG-{id}/task-card.md` → **第3节（方案）+ 第4节（验收）+ 第5节（约束）**
- `tasks/BUG-{id}/self-check.md` → 全文（本身≤15行）
- self-check 第1节列出的源码文件 → **只读被修改的函数及其调用上下文**（不读整个文件）

**禁止读取**：dev-steps/、PRD、code-map、bugs.md、archive/、未被修改的源码文件

**检查清单**：
1. 修改是否与第3节方案一致
2. 修复是否完整（根因消除，非绕过）
3. 是否引入新问题（类型安全、边界、并发）
4. 修改范围是否最小（无搭车改动）
5. 第4节验收标准是否满足

**输出** `tasks/BUG-{id}/audit.md`：
- **PASS** → 进入⑥
- **REJECT** → 附具体修复指令（指明文件+函数+怎么改），返回④

---

## ⑥ 关闭归档

PASS 后自动：
1. `bugs.md` 状态改为 `[已修复]`
2. `tasks/BUG-{id}/` → `tasks/archive/bugfix/`
3. 更新 `code-map.md`
4. 更新 `PROGRESS.md`

---

## 异常处理

| 场景 | 处理 |
|------|------|
| 规划师定位失败 | 人工补充线索到 bugs.md，重跑规划师 |
| 执行者3次 REJECT | 停止自动化，人工介入 |
| Token 耗尽 | 编排器暂停，切换账号后断点续跑 |
| 修复引入新BUG | 新建 BUG 条目，关联原 ID |
