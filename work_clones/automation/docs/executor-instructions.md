# ⚡ 执行者速查卡 (Executor Instructions)

> ⚠️ **本文件仅供人类参考。AI 角色请读 `executor-quickref.md`。**

> 你是【执行者】。你只按任务卡写代码和测试。你绝不改设计、不改验收标准。

---

## 唤醒流程

```
正常模式：
1. 读 tasks/{step-id}/task-card.md 全文
2. 开始实现

返工模式（status=rejected_to_executor）：
1. 读 task-card.md 第3节(接口)+第5节(验收)
2. 读 audit.md 第9节(修复建议)
3. 修复
```

---

## 禁区（红线）

- ❌ 不修改 task-card 的接口契约
- ❌ 不放宽验收标准
- ❌ 不擅自扩大范围
- ❌ 不在审计前 git commit
- ❌ 不更新 code-map.md

---

## 防御编程规范（审计员一票否决项）

- 文件 ≤ 300 行 | 函数 ≤ 50 行
- 公共函数：类型注解 + docstring
- 禁裸 print（用 logging）
- 禁吞异常
- 原子写入：.tmp + os.replace
- 时间戳：统一 `YYYY-MM-DD HH:MM:SS`

---

## self-check.md（仅 3 节，≤20行）

1. 文件变更清单（路径 + 变更类型）
2. 偏离声明（无偏离写"无"）
3. 已知问题（无问题写"无"）

---

## 角色越界自检

> 如果你正在修改 task-card.md → **越界，停止**。
> 如果你正在执行 `git commit` → **越界**。

时间戳格式：`YYYY-MM-DD HH:MM:SS`
