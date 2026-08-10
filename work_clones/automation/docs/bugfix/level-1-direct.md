# L1 直接修（耗时：几分钟）

## 适用场景

- 属性名/变量名拼写错误
- 漏了一行 import 或初始化
- 配置值写错
- 明显的逻辑笔误
- traceback 直接指向出错行

## 流程

```
① 发现 → ② 确认根因 → ③ 修改 → ④ 验证 → ⑤ 记录
```

### ② 确认根因
- 读错误信息中的文件名+行号
- 能一句话说清"因为X所以Y"

### ③ 修改规则
- 只改引发问题的那一行/几行
- 不顺手重构
- 不改接口签名

### ④ 验证
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_相关模块.py -v
```

### ⑤ 记录
在 `tasks/bugs.md` 中更新为 `[已修复]`。

## 不需要
- task-card / self-check / audit
- 读 code-map
