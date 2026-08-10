# 任务卡：5.5 长路径与特殊字符测试

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-19 23:45:52
> 任务卡版本：5.5-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.5

## 1. 任务范围

做：
- 新增 `tests/integration/test_path_edge_cases.py`（长路径、中文、emoji、特殊字符、保留名等边界测试）

不做：
- 不修改任何 src/ 代码（纯测试）
- 不做性能测试（5.6 覆盖）
- 不做手动测试脚本（只写 pytest 可自动运行的用例）

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.4 | `Syncer.copy_file(src, dst, stop_flag)` |
| 2.4 | `Syncer.copy_symlink(src, dst)` |
| 2.1 | `ExcludeFilter.should_exclude(path)` |
| 1.2 | `to_long_path(p) -> str`（长路径前缀） |

## 3. 接口契约

无新公共接口。产出物是测试文件。

测试文件结构：
```python
"""tests/integration/test_path_edge_cases.py — 路径边界情况集成测试。"""

# 测试矩阵覆盖：
# - 长路径（261/500/1000 字符）
# - 中文路径
# - emoji 文件名
# - 特殊字符文件名（空格、#、&、%、()）
# - 连续点（a..b.txt）
# - Windows 保留名（CON/PRN/AUX）→ 不崩溃
# - 长文件名（250 字符）
# - 软链接
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 长路径创建 | `\\?\` 前缀 + `os.makedirs` | Windows 默认 260 限制 | 先 `os.path.abspath` 再加前缀 |
| 保留名测试 | mock FileEvent 而非真创建 | Windows 无法创建 CON.txt | 验证不崩溃即可 |
| symlink 测试 | `os.symlink` + try/except OSError | 需开发者模式权限 | 无权限时 `pytest.skip` |
| emoji 测试 | 直接创建 `😀.txt` | Win10+ 支持 | NTFS 4.0+ 无问题 |
| 测试隔离 | 每个用例用 `tmp_path` | 互不干扰 | — |
| wait 工具 | `wait_until(predicate, timeout)` | 异步同步需等待 | G5：不用 sleep 死等 |

## 4.1 易错点详解

### G5：测试等待不靠谱

```python
def wait_until(predicate, timeout=10.0, interval=0.2):
    """轮询等待 predicate 为 True。"""
    start = time.time()
    while time.time() - start < timeout:
        if predicate():
            return True
        time.sleep(interval)
    return False
```

关键点：
- 所有需要等待同步完成的断言前用 `wait_until`
- 不要 `time.sleep(3)` 后直接 assert
- timeout 设 10 秒（路径测试文件小，不需要太长）

### G4：长路径必须加 `\\?\` 前缀

```python
def _make_long_path(tmp_path: Path, target_len: int) -> Path:
    """创建指定长度的深层路径。"""
    # Windows 需要 \\?\ 前缀才能超 260
    current = tmp_path
    segment = "深层目录"  # 4 字符
    while len(str(current)) < target_len - 20:
        current = current / segment
    # 创建目录
    long_str = "\\\\?\\" + str(current.resolve())
    os.makedirs(long_str, exist_ok=True)
    return current
```

关键点：
- `\\?\` 前缀必须配合绝对路径
- 先 resolve() 再拼前缀
- `os.makedirs` 而非 `Path.mkdir`（后者不支持 `\\?\`）

### G1：保留名测试不崩溃

```python
def test_reserved_name_not_crash():
    """验证 Windows 保留名事件不导致崩溃。"""
    # mock 一个 FileEvent(src_path=Path("C:/sync/CON.txt"))
    # 提交给 manager → 应被跳过或记 WARNING，不 raise
```

关键点：
- 不需要真创建 CON.txt（Windows 不允许）
- 只验证程序不崩溃、不死循环

## 5. 验收标准

- [ ] `tests/integration/test_path_edge_cases.py` 存在
- [ ] 长路径 261 字符：Syncer.copy_file 成功
- [ ] 长路径 500 字符：copy_file 成功
- [ ] 长路径 1000 字符：copy_file 成功
- [ ] 中文路径：复制成功，内容正确
- [ ] emoji 文件名 `😀.txt`：复制成功，内容正确
- [ ] 特殊字符 `file #1 (copy).txt`：复制成功
- [ ] 特殊字符 `a&b%c.txt`：复制成功
- [ ] 连续点 `a..b.txt`：复制成功
- [ ] 长文件名 250 字符：复制成功
- [ ] Windows 保留名事件：不崩溃（跳过或 WARNING）
- [ ] 软链接：copy_symlink 成功（无权限时 skip）
- [ ] 所有测试用 `tmp_path` 隔离
- [ ] 等待同步用 `wait_until`，不用 `sleep` 死等
- [ ] 无裸 print
- [ ] 文件 ≤ 300 行
- [ ] pytest tests/integration/test_path_edge_cases.py -v 全绿

## 6. 测试要点

- copy_file: src 路径 261 字符 → success
- copy_file: src 路径 500 字符 → success
- copy_file: src 路径 1000 字符 → success
- copy_file: 中文目录 + 中文文件名 → 内容正确
- copy_file: emoji 文件名 → 内容正确
- copy_file: 含空格/#/&/%/() 的文件名 → 内容正确
- copy_file: 连续点文件名 → 内容正确
- copy_file: 250 字符文件名 → 内容正确
- 保留名: mock CON.txt 事件 → 不崩溃
- symlink: 创建 symlink → copy_symlink 产生 symlink（非普通文件）
- symlink: 无权限 → pytest.skip
