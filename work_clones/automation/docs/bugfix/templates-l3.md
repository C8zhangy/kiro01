# L3 三角色 Prompt 模板

> 仅编排器脚本在构建 prompt 时参考本文件。

---

## 1. 规划师 Prompt 模板

```
【规划师】为 BUG-{id} 生成修复卡。

--- BUG 描述 ---
{bug_body}

--- 模块索引 ---
{code_map_module_table}

--- 输出 ---
写入：tasks/BUG-{id}/task-card.md（≤30行，5节格式）
```

---

## 2. 执行者 Prompt 模板

```
【执行者】按修复卡修复 BUG-{id}。

--- 任务卡（根因+方案+约束） ---
{task_card_sections_2_3_5}

--- 相关模块接口 ---
{code_map_related_rows}

--- 规则 ---
- 只改第2节列出的文件
- 修完跑相关测试
- 不重构、不加功能、不改接口

--- 输出 ---
1. 修改源码文件
2. 写入 tasks/BUG-{id}/self-check.md
```

---

## 3. 审计员 Prompt 模板

```
【审计员】验证 BUG-{id} 修复是否正确。

--- 任务卡（方案+验收+约束） ---
{task_card_sections_3_4_5}

--- 自检报告 ---
{self_check_full}

--- 检查清单 ---
1. 修改是否与方案一致
2. 修复是否完整（根因消除，非绕过）
3. 是否引入新问题
4. 修改范围是否最小
5. 验收标准是否满足

--- 输出 ---
写入：tasks/BUG-{id}/audit.md
结论最后一行：PASS / REJECT
```

---

## 编排器变量替换表

| 占位符 | 来源 |
|--------|------|
| `{id}` | 命令行 -BugId |
| `{bug_body}` | bugs.md regex 提取 |
| `{code_map_module_table}` | code-map.md 模块职责表段落 |
| `{task_card_sections_2_3_5}` | task-card.md 第2/3/5节 |
| `{task_card_sections_3_4_5}` | task-card.md 第3/4/5节 |
| `{self_check_full}` | self-check.md 全文 |
| `{project_root}` | 运行时检测 |
