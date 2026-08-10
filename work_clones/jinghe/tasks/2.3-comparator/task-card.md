# 任务卡：2.3 文件比对与 diff 算法

> 规划者：planner-window
> 创建时间：2026-05-18 20:08:19
> 任务卡版本：2.3-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.3

---

## 1. 任务范围

**做什么**：
- 在 `src/core/comparator.py` 中追加 `DiffResult` 数据类和 `Comparator` 类
- 创建 `tests/unit/test_comparator.py`，覆盖所有验证用例

**不做什么**：
- 不修改已有的 `FileMetadata` 和 `FolderScanner`（步骤 2.2 已完成）
- 不实现同步执行动作（步骤 2.4 的事）
- 不实现冲突解决策略（步骤 2.6 的事）

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 2.2 | `src/core/comparator.py` part 1 | `FileMetadata(rel_path, size, mtime, is_dir, is_symlink, attributes)` |

---

## 3. 接口契约

**文件**：`src/core/comparator.py`（追加到已有文件中）

```python
import hashlib
from dataclasses import dataclass, field


@dataclass
class DiffResult:
    """双向扫描比对结果。

    Attributes:
        only_in_a: 仅在 A 侧存在的相对路径列表
        only_in_b: 仅在 B 侧存在的相对路径列表
        both_diff: 两边都有但内容不同的条目 [(rel_path, a_meta, b_meta), ...]
        both_same: 两边都有且快速比对判定相同的相对路径列表
        type_conflict: 两边同名但类型不同（一端文件、另一端目录）的相对路径列表
    """
    only_in_a: list[str] = field(default_factory=list)
    only_in_b: list[str] = field(default_factory=list)
    both_diff: list[tuple[str, FileMetadata, FileMetadata]] = field(default_factory=list)
    both_same: list[str] = field(default_factory=list)
    type_conflict: list[str] = field(default_factory=list)


class Comparator:
    """文件比对工具类。

    提供快速比对、哈希比对和完整 diff 算法。
    所有方法为 staticmethod，无状态。
    """

    @staticmethod
    def quick_equal(a: FileMetadata, b: FileMetadata, mtime_tolerance: float = 2.0) -> bool:
        """快速判断两个文件元数据是否"相同"。

        比较顺序（短路优化）：
        1. size 不等 → False
        2. |mtime_a - mtime_b| > mtime_tolerance → False
        3. 以上都通过 → True

        注意：不比较文件内容。对于需要确认的场景，调用 hash_equal。

        Args:
            a: A 侧文件元数据
            b: B 侧文件元数据
            mtime_tolerance: mtime 容差（秒），默认 2.0（FAT32 精度）

        Returns:
            True 表示快速判定为相同
        """

    @staticmethod
    def hash_equal(a_path: Path, b_path: Path, algo: str = "blake2b") -> bool:
        """通过哈希比对两个文件内容是否完全相同。

        流式读取，每次 8192 字节，适合大文件。
        仅在 quick_equal 不可信时显式调用（性能开销大）。

        Args:
            a_path: A 侧文件绝对路径
            b_path: B 侧文件绝对路径
            algo: 哈希算法名（默认 blake2b，比 md5/sha256 更快）

        Returns:
            True 表示内容完全相同

        Raises:
            FileNotFoundError: 任一文件不存在时
            OSError: 读取失败时
        """

    @staticmethod
    def diff(
        a_meta: dict[str, FileMetadata],
        b_meta: dict[str, FileMetadata],
    ) -> DiffResult:
        """对比两侧扫描结果，输出五类差异。

        算法：以两侧 keys 的并集遍历，O(N+M) 复杂度。

        分类逻辑：
        - key 仅在 a_meta → only_in_a
        - key 仅在 b_meta → only_in_b
        - key 两边都有：
          - a.is_dir != b.is_dir → type_conflict
          - quick_equal(a, b) 为 True → both_same
          - 否则 → both_diff

        Args:
            a_meta: A 侧扫描结果 {rel_path: FileMetadata}
            b_meta: B 侧扫描结果 {rel_path: FileMetadata}

        Returns:
            DiffResult 实例
        """
```

**hash_equal 内部实现约束**：
- 流式读取，chunk_size = 8192
- 使用 `hashlib.new(algo)` 获取哈希对象
- 两个文件同步推进，不是分别计算后再比
- 实际实现：分别计算两文件哈希再比 digest（更简洁，性能差异可忽略）

**异常约定**：
- `quick_equal`：不抛异常（纯内存操作）
- `hash_equal`：让 FileNotFoundError / OSError 自然上抛
- `diff`：不抛异常（纯内存操作）

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| mtime 容差 2.0 秒 | 经验值 | FAT32 时间精度 2 秒，NTFS 100ns；2 秒兼容最差情况 |
| hash 算法 blake2b | 比 MD5 安全、比 SHA256 快 | 本项目不需要密码学安全，但 blake2b 兼具速度和碰撞安全 |
| hash_equal 流式 8KB | 每次 8192 字节 | 平衡内存和系统调用频率 |
| diff 不自动调用 hash | 只用 quick_equal | hash 开销大，由上层决定是否精确比对 |
| type_conflict 独立分类 | 不混入 both_diff | 类型冲突需要特殊处理策略（不是简单覆盖） |
| DiffResult 用普通 dataclass | 不用 frozen | 调用方可能需要后续修改（如过滤） |

---

## 5. 验收标准

- [ ] `DiffResult` 数据类存在，5 个字段
- [ ] `Comparator` 类存在，3 个静态方法
- [ ] 所有方法有类型注解 + docstring
- [ ] `quick_equal`：size 不同 → False
- [ ] `quick_equal`：size 同、mtime 差 1 秒（容差内）→ True
- [ ] `quick_equal`：size 同、mtime 差 5 秒（超容差）→ False
- [ ] `quick_equal`：size 同、mtime 完全相同 → True
- [ ] `hash_equal`：内容相同的两个文件 → True
- [ ] `hash_equal`：内容不同的两个文件 → False
- [ ] `hash_equal`：流式读取（不一次性读整个文件到内存）
- [ ] `diff`：两边完全相同 → only_in_* 为空，both_same 包含所有 key
- [ ] `diff`：A 多一个文件 → only_in_a 含该 key
- [ ] `diff`：B 多一个文件 → only_in_b 含该 key
- [ ] `diff`：同 key、size/mtime 不同 → both_diff 含该 key
- [ ] `diff`：同 key、一端文件一端目录 → type_conflict 含该 key
- [ ] comparator.py 整体 ≤ 300 行
- [ ] 每个方法 ≤ 50 行
- [ ] 无裸 print
- [ ] `tests/unit/test_comparator.py` 全绿

---

## 6. 验证用例

**用例 1：quick_equal 相同**
```python
def test_quick_equal_same():
    a = FileMetadata("x", 100, 1000.0, False, False, 0)
    b = FileMetadata("x", 100, 1001.0, False, False, 0)  # 差1秒，容差内
    assert Comparator.quick_equal(a, b)
```

**用例 2：quick_equal size 不同**
```python
def test_quick_equal_size_diff():
    a = FileMetadata("x", 100, 1000.0, False, False, 0)
    b = FileMetadata("x", 200, 1000.0, False, False, 0)
    assert not Comparator.quick_equal(a, b)
```

**用例 3：quick_equal mtime 超容差**
```python
def test_quick_equal_mtime_exceed():
    a = FileMetadata("x", 100, 1000.0, False, False, 0)
    b = FileMetadata("x", 100, 1005.0, False, False, 0)  # 差5秒
    assert not Comparator.quick_equal(a, b)
```

**用例 4：hash_equal 相同内容**
```python
def test_hash_equal_same(tmp_path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("hello world")
    f2.write_text("hello world")
    assert Comparator.hash_equal(f1, f2)
```

**用例 5：hash_equal 不同内容**
```python
def test_hash_equal_diff(tmp_path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("hello")
    f2.write_text("world")
    assert not Comparator.hash_equal(f1, f2)
```

**用例 6：diff 完整场景**
```python
def test_diff_full():
    same = FileMetadata("f2", 10, 1000.0, False, False, 0)
    a_meta = {
        "f1": FileMetadata("f1", 10, 1000.0, False, False, 0),
        "f2": same,
        "f3": FileMetadata("f3", 10, 1000.0, False, False, 0),
    }
    b_meta = {
        "f2": same,
        "f3": FileMetadata("f3", 20, 2000.0, False, False, 0),  # 不同
        "f4": FileMetadata("f4", 10, 1000.0, False, False, 0),
    }
    d = Comparator.diff(a_meta, b_meta)
    assert "f1" in d.only_in_a
    assert "f4" in d.only_in_b
    assert "f2" in d.both_same
    assert any(t[0] == "f3" for t in d.both_diff)
```

**用例 7：type_conflict**
```python
def test_diff_type_conflict():
    a_meta = {"x": FileMetadata("x", 10, 1000.0, False, False, 0)}  # 文件
    b_meta = {"x": FileMetadata("x", 0, 1000.0, True, False, 0)}   # 目录
    d = Comparator.diff(a_meta, b_meta)
    assert "x" in d.type_conflict
```

**用例 8：两边完全相同**
```python
def test_diff_identical():
    meta = {"a": FileMetadata("a", 10, 1000.0, False, False, 0)}
    d = Comparator.diff(meta, dict(meta))
    assert d.only_in_a == []
    assert d.only_in_b == []
    assert d.both_diff == []
    assert d.type_conflict == []
    assert "a" in d.both_same
```

运行命令：`pytest tests/unit/test_comparator.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| mtime 容差太大漏检真实变更 | 2 秒是最低保障；后续可通过 hash 精确确认 |
| hash 大文件内存爆炸 | 流式 8KB chunk 读取 |
| diff 列表顺序不稳定 | 测试中用 set 或 sorted 比对 |
| comparator.py 加上 part 2 可能超 300 行 | 注意精简；如果逼近 300 行，DiffResult 可提取到单独文件 |

---

## 8. 自检指南

1. 确认 `DiffResult` 5 个字段与第 3 节一致
2. 确认 `Comparator` 3 个方法签名一致
3. 确认 `quick_equal` 的短路逻辑：先 size 后 mtime
4. 确认 `hash_equal` 流式读取（不是 `read()` 整个文件）
5. 确认 `diff` 的分类逻辑覆盖 type_conflict
6. 确认 comparator.py 整体 ≤ 300 行（含 part 1 的 FileMetadata + FolderScanner）
7. 如果超 300 行，将 DiffResult + Comparator 拆到 `src/core/diff.py`
8. 跑 `pytest tests/unit/test_comparator.py -v` 全绿
9. 确认之前的 test_scanner.py 仍然全绿
10. 更新 `docs/code-map.md`

---

## 9. 退回条件

以下情况执行者应退回：
- comparator.py 加上 part 2 后超过 300 行，需规划者决定拆分方案（当前约定：超了就拆，DiffResult + Comparator 进 `src/core/diff.py`）
- 对 hash_equal 是否需要处理文件被锁定的情况有疑问（当前约定：让 OSError 上抛，不在此层处理）
- 对 quick_equal 中是否应比较 attributes 有疑问（当前约定：不比较，attributes 变更不算内容变更）
