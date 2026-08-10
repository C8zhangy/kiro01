# 根因定位方法论

> 按需读取。只在"不确定根因在哪"时才需要本文件。

## 方法一：错误信息直接定位（最快）

适用：有明确 traceback

```
Traceback (most recent call last):
  File "src/ui/panel_classify.py", line 42, in on_start
    cfg.storage.db_path
AttributeError: 'LoadedConfig' object has no attribute 'storage'
```

操作：直接去报错文件+行号，看那一行为什么出错。

## 方法二：日志断点法（适合静默失败）

适用：操作后无报错但无预期结果

```
预期日志流：A → B → C → D → E
实际日志流：A → B → C → （停了）
→ 问题在 C→D 之间
```

操作：去看 C 执行完之后、D 应该开始之前的代码。

## 方法三：二分法（适合长流程/大文件）

适用：可疑范围太大，无法一眼看出

操作：
1. 在可疑区间中点加 `LOGGER.debug("checkpoint-X")`
2. 运行一次
3. checkpoint 出现 → 问题在后半段；没出现 → 前半段
4. 重复缩小到具体行

## 方法四：对比法（适合"以前好的现在坏了"）

适用：功能曾经正常，某次改动后坏了

```powershell
# 查看最近改动
git diff HEAD~5 --stat
git log --oneline -10

# 二分定位引入问题的提交
git bisect start
git bisect bad
git bisect good <已知正常的commit>
```

## 方法五：搜索法（适合"这个东西在哪里"）

适用：需要找函数调用点、配置引用、错误信息来源

```powershell
# 搜索函数/变量
Select-String -Path "src\**\*.py" -Pattern "函数名" -Recurse

# 搜索配置引用
Select-String -Path "src\**\*.py" -Pattern "config\.xxx" -Recurse

# 搜索错误提示文本
Select-String -Path "src\**\*.py" -Pattern "无法连接" -Recurse
```

## 方法六：依赖链追踪（适合"为什么这个值不对"）

适用：某变量值异常，需要追溯来源

```
变量 X 在第50行是 None
  → X = get_something() 的返回值（第45行）
    → get_something() 在条件Y下 return None
      → 条件Y为什么被触发？
        → 继续往上追...
```

## 选择建议

| 你的情况 | 用哪个方法 |
|----------|-----------|
| 有 traceback | 方法一 |
| 无报错但功能不工作 | 方法二 |
| 可疑范围太大 | 方法三 |
| 以前好的现在坏了 | 方法四 |
| 不知道某函数在哪被调用 | 方法五 |
| 某个值不对但不知道为什么 | 方法六 |
