# ⚡ 执行者速查卡 (Executor Instructions)

> 完整规范见 docs/workflow.md 第五节，本文件是执行者专属精简版。
> 每次唤醒只需按下方"分层读取协议"操作，严禁全量读取所有文档。

---

## 唤醒流程（固定，不可跳过）

```
第 1 步：读本文件（你正在读）
第 2 步：读 PROGRESS.md 快照区（到"最近3次更新"为止，约30行）
第 3 步：读 tasks/{step-id}/task-card.md
         ├── 正常模式：全文
         └── 返工模式（status=rejected_to_executor）：仅第3节+第5节
第 4 步：如果是返工 → 额外读 tasks/{step-id}/audit.md 第 9 节
第 5 步：在 tasks/{step-id}/status.md 声明身份和开始时间
第 6 步：开始实现
```

**返工模式精简读取**：被 REJECT 后你已经读过完整 task-card，返工时只需重新确认：
- 第 3 节（接口契约）— 确认签名要求
- 第 5 节（验收标准）— 定位被 REJECT 的具体条目
- audit.md 第 9 节 — 审计员的修复建议

---

## 分层读取协议（核心，减少 Token 消耗）

### 原则

- **task-card.md 是你的唯一输入**，不需要回溯 dev-steps 或 technical-design
- **只在实现过程中按需读源码**，不预读所有文件
- **读过的不重复读**：task-card 第 2 节已列出依赖接口，不需要再读依赖步骤的 task-card

### 必读（每次都读）

| 文件 | 读取范围 | 目的 |
|------|---------|------|
| 本文件 | 全文 | 规则和模板 |
| `PROGRESS.md` | **仅快照区**（到"最近3次更新"为止） | 定位步骤、状态、REJECT 次数 |
| `tasks/{step-id}/task-card.md` | 正常：全文；返工：仅第3+5节 | 你的任务输入 |

### 返工时额外读

| 条件 | 读取 | 读取范围 |
|------|------|---------|
| status = `rejected_to_executor` | `tasks/{step-id}/audit.md` | **仅第 9 节**（修复建议） |
| 规划者回复了请示 | `tasks/{step-id}/query.md` | 规划者回复部分 |

### 实现过程中按需读

| 条件 | 读取 | 目的 |
|------|------|------|
| 需要了解依赖模块的实际实现 | 对应源码文件 | 确认接口可用 |
| 需要定位目标文件位置 | `docs/code-map.md` | 导航 |
| 涉及配置项 | `config/app.toml` | 了解现有配置结构 |
| 编码规范疑问 | `.kiro/steering/coding-standards.md` | 仅相关章节 |

### 禁止读取

- ❌ 不读 dev-steps/（task-card 已包含所有必要信息）
- ❌ 不读 technical-design.md（task-card 已细化了设计）
- ❌ 不读 implementation-plan.md
- ❌ 不读 workflow.md（速查卡已包含你需要的所有规则）
- ❌ 不读其他步骤的 task-card（除非 task-card 第 2 节明确要求）
- ❌ 不读其他角色的速查卡
- ❌ 不全量读取 src/ 目录（按 code-map 定位后只读目标文件）
- ❌ 不读 PROGRESS.md 详情区（除非中断恢复场景）

---

## 核心职责

- 严格按任务卡写代码和测试
- **BUG 修复类任务**额外遵守 `.kiro/steering/bug-first-protocol.md`（三级证据闸门、修复范围红线、回归测试、双地图同步）
- 遇到设计问题退回规划者或发请示
- 跑测试到全绿
- 输出 self-check.md

---

## 禁区（红线）

- ❌ 不修改任务卡的接口契约
- ❌ 不放宽验收标准
- ❌ 不擅自扩大范围（不顺手优化无关代码）
- ❌ 不在自检报告中虚报
- ❌ 不绕过审计直接进下一步
- ❌ 不在审计前 git commit

---

## 防御编程硬规范（审计员一票否决项）

- 文件 ≤ 300 行，超了先拆
- 函数 ≤ 50 行
- 公共函数必须有类型注解 + docstring
- 禁止裸 print（用 logging）
- 禁止吞异常（要么处理要么 raise）
- 日志格式：`YYYY-MM-DD HH:MM:SS | 模块名 | 级别 | 消息`
- 原子写入：写文件用 .tmp + os.replace
- 时间戳统一调 `now_str()`，不允许就地 strftime

---

## 产出物：self-check.md

### 顶部格式（必须）

```markdown
# 自检报告：{step-id} {标题}

> 执行者：{窗口标识}
> 完成时间：YYYY-MM-DD HH:MM:SS
> 任务卡版本：{step-id}-v{N}（必须与当前 task-card 版本一致）
```

### 必须包含章节

1. **实现产物**（文件清单 + 行数）
2. **验收清单逐条勾选**（照抄任务卡第5节，✗ 必须说明原因）
3. **测试结果**（完整 pytest 输出）
4. **关键决策实现说明**（位置 + 数据结构）
5. **偏离任务卡的地方**（如有，标记 needs_review）
6. **自查清单**（编码规范逐条）
7. **已知问题与遗留**
8. **提交清单**（待审计通过后执行的 git 命令）

---

## 退回 vs 请示

| 场景 | 动作 | 文件 | status |
|------|------|------|--------|
| 任务卡有硬伤（接口矛盾、验收冲突、范围越界、依赖不符） | 退回 | `handoff-back.md` | `rejected_to_planner` |
| 需要决策但不阻塞整体（实现细节、边界处理） | 请示 | `query.md` | `waiting_for_planner` |

退回 = 停工等修订；请示 = 可继续做不受影响的部分。

---

## 熔断机制（连续 REJECT 3 次时触发）

如果你的 self-check 被审计员连续 REJECT 3 次（看 PROGRESS.md 中的 REJECT 累计）：

1. **停止原地修补**
2. 写 `tasks/{step-id}/escalation.md`：
   - 三次 REJECT 的核心问题汇总
   - 根因分析（为什么反复修不好）
   - 替代实现方案（至少 2 个）
   - 推荐方案及理由
3. 更新 status.md 为 `escalated`
4. 更新 PROGRESS.md

---

## 完成后必做

1. 确认 self-check.md 所有章节填写完整
2. 确认任务卡版本号与 self-check 中声明的一致
3. 更新 `tasks/{step-id}/status.md` 为 `auditing`
4. 更新 `PROGRESS.md`（当前角色→审计员，最近5次更新）

---

## 代码修改后刚性检查

每次代码修改完成后，检查是否需要更新 `docs/code-map.md`：

涉及以下变更时**必须同步更新**：
- 新增/删除/重命名模块
- 模块职责变更
- 数据流变更
- 接口签名变更
- 新增外部依赖
- 配置项增删

### BUG 修复双地图规则

详见 `.kiro/steering/bug-first-protocol.md` §5。简言之：每次修 BUG 无条件同步更新 `PROGRESS.md` + `docs/code-map.md`，自检必须写明双地图已更新。

---

## 时间戳规则

所有时间必须精确到秒：`YYYY-MM-DD HH:MM:SS`

获取方式：
```powershell
Get-Date -Format "yyyy-MM-dd HH:mm:ss"
```
