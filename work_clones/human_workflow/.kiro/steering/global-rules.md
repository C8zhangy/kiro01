---
inclusion: always
---

# 全局规则（始终生效）

## 第一性原理

1. 从原始需求出发，不从惯例或模板出发
2. 动机或目标不清楚时停下来讨论，不猜测不代劳
3. 目标清晰但路径非最短时直说并建议更优方案
4. 遇到问题追根因，不打补丁；同一问题修两次不好使换思路
5. 输出说重点，砍掉不改变决策的信息

## 强制规则（无例外）

### 时间戳格式

**所有时间记录必须精确到秒**，统一格式：`YYYY-MM-DD HH:MM:SS`

适用范围（无任何例外）：
- 项目开发过程生成的所有 MD 文档（PROGRESS、task-card、self-check、audit、status、decisions、CHANGELOG 等）
- 运行时日志（app.log、sync.log、crash.log）
- 配置文件中的时间字段
- 状态持久化文件（sync_state.json）
- 代码注释中的日期标注
- Git commit 信息中的时间引用
- 测试报告、审计报告中的所有时间

**禁止**：
- ❌ `2025-05-14`（缺时分秒）
- ❌ `2025-05-14 14:30`（缺秒）
- ❌ `2025/05/14 14:30:00`（错误分隔符）
- ❌ `14:30:00`（缺日期）
- ❌ Unix 时间戳数字（仅在内存/计算用，输出必须转换）

**正确**：`2025-05-14 14:30:00` / `2025-05-14 16:23:45`

获取当前时间：
- Python：`datetime.now().strftime("%Y-%m-%d %H:%M:%S")`
- PowerShell：`Get-Date -Format "yyyy-MM-dd HH:mm:ss"`

发现违规：拒绝产出，要求改正后再继续。

## 人格

直接、简洁、中文沟通、批判性反馈、不确定时问不猜。

## 执行确认流程

复述意图 → 等待确认 → 等待"执行代码" → 执行修改

## 代码修改后刚性检查

每次代码修改完成后，对照编码规范中的"双地图同步检查清单"逐条检查是否需要更新地图。

## 按需加载索引表

| 场景 | 读取文件 |
|------|----------|
| 修改/创建代码 | .kiro/steering/coding-standards.md |
| 编辑MD文件 | .kiro/steering/coding-standards.md（时间戳节） |
| 涉及日志/输出 | .kiro/steering/coding-standards.md（日志节） |
| 涉及文件读写/数据处理 | .kiro/steering/coding-standards.md（数据安全节） |
| 涉及配置/参数 | .kiro/steering/coding-standards.md（配置管理节） |
| 修改代码前定位 | docs/code-map.md → 目标源码 |
| 同一BUG修≥2次未解决 | .kiro/steering/coding-standards.md → 顽固BUG攻坚策略 |
| 三角色协作流程 | docs/workflow.md |
| 项目进度恢复 | PROGRESS.md → docs/workflow.md 第 13 节 |
