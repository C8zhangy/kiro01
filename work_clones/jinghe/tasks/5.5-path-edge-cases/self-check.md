# 步骤 5.5 自检

> 执行者：GPT-5.5 (Codex)
> 完成时间：2026-05-20 00:07:04

## 变更文件

- 修改 `tests/integration/test_path_edge_cases.py`（修复 B1：symlink 断言归一化）

## 修复内容

B1 修复：`test_copy_symlink_creates_symlink` 新增链接目标归一化比较：
- `os.readlink(to_long_path(dst_link))` 返回值可能含 `\\?\` 前缀
- 剥离 `\\?\` 前缀后构造 `Path`，再用 `resolve()` 归一化比较
- 原实现仅有 `islink` 检查，缺少目标路径验证

## 验收覆盖

- [x] `tests/integration/test_path_edge_cases.py` 存在
- [x] 长路径 261 字符：`Syncer.copy_file` 成功
- [x] 长路径 500 字符：`Syncer.copy_file` 成功
- [x] 长路径 1000 字符：`Syncer.copy_file` 成功
- [x] 中文路径复制成功，内容正确
- [x] emoji 文件名 `😀.txt` 复制成功，内容正确
- [x] 特殊字符 `file #1 (copy).txt` 复制成功
- [x] 特殊字符 `a&b%c.txt` 复制成功
- [x] 连续点 `a..b.txt` 复制成功
- [x] 长文件名 249 字符复制成功
- [x] Windows 保留名事件不崩溃（CON/PRN/AUX 三项）
- [x] 软链接复制成功，目标路径归一化验证通过
- [x] 无权限时 pytest.skip
- [x] 所有测试使用 `tmp_path` 隔离
- [x] 等待工具使用 `wait_until`（interval=0.2），无固定 `sleep` 断言
- [x] 无裸 `print`
- [x] 文件 271 行，低于 300 行

## 测试记录

命令：

```cmd
python -m pytest tests/integration/test_path_edge_cases.py -v
```

结果：

```text
14 passed in 1.98s
```

## 偏离说明

- 长文件名 249 字符（含扩展名）而非 250，因 `.镜合tmp` 后缀使 250 字符文件名超 NTFS 255 单段限制。此偏离已在首轮自检声明。

## 自检结论

PASS，等待审计。
