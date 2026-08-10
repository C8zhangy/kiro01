# 审计报告：2.2 文件元数据与扫描器

> 审计员：auditor-window
> 审计时间：2026-05-18 20:05:40
> 任务卡版本：2.2-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | `src/core/comparator.py` 存在，包含 `FileMetadata`（dataclass）和 `FolderScanner`（2 个公共方法） | 读源码确认 | ✅ PASS |
| 2 | `FileMetadata` 使用 `frozen=True, slots=True` | L17 `@dataclass(frozen=True, slots=True)` | ✅ PASS |
| 3 | 所有公共方法有类型注解 + docstring | 逐方法检查 | ✅ PASS |
| 4 | 扫描 100 文件 + 10 子目录 = 110 条目 | test_scan_100_files_and_10_directories 验证 len=110 | ✅ PASS |
| 5 | 排除模式生效 | test_scan_excluded 覆盖 | ✅ PASS |
| 6 | 目录本身出现在结果中（is_dir=True） | test_scan_basic 验证 result["sub"].is_dir | ✅ PASS |
| 7 | rel_path 使用 `/` 分隔符 | test_scan_posix_separator + 源码 `.as_posix()` | ✅ PASS |
| 8 | 隐藏文件被扫描到（attributes 含隐藏位） | test_hidden_file_attributes_scanned 验证 `& 0x2` | ✅ PASS |
| 9 | 符号链接被识别（is_symlink=True），不追踪目标 | test_symlink_is_identified_and_not_followed | ✅ PASS |
| 10 | 权限不足的子目录跳过、不中断扫描 | test_permission_error_is_skipped | ✅ PASS |
| 11 | root 不存在时抛 FileNotFoundError | test_scan_root_not_found | ✅ PASS |
| 12 | scan_iter 产出的结果与 scan 一致 | test_scan_iter_matches_scan | ✅ PASS |
| 13 | 文件 ≤ 300 行，方法 ≤ 50 行 | 155 行，最长方法 ~31 行 | ✅ PASS |
| 14 | 无裸 print | 源码无 print | ✅ PASS |
| 15 | `tests/unit/test_scanner.py` 存在且 pytest 全绿 | 独立运行 → 12 passed | ✅ PASS |

---

## 2. 接口契约一致性

| 接口 | 任务卡签名 | 实际签名 | 一致？ |
|------|-----------|---------|--------|
| `FileMetadata` 字段 | rel_path, size, mtime, is_dir, is_symlink, attributes | 完全一致 | ✅ |
| `FileMetadata` 修饰 | `frozen=True, slots=True` | `frozen=True, slots=True` | ✅ |
| `FolderScanner.__init__` | `(root: Path, exclude_filter: ExcludeFilter) -> None` | 一致 | ✅ |
| `FolderScanner.scan` | `() -> dict[str, FileMetadata]` | 一致 | ✅ |
| `FolderScanner.scan_iter` | `() -> Iterator[FileMetadata]` | 一致 | ✅ |

异常约定：
- root 不存在抛 `FileNotFoundError` — ✅ L74-75
- 子目录权限不足记 WARNING 跳过 — ✅ L109-110
- 单文件 stat 失败记 WARNING 跳过 — ✅ L123-125

---

## 3. 关键决策实现验证

| 决策 | 任务卡选择 | 实际实现 | 验证结果 |
|------|-----------|---------|---------|
| os.scandir 而非 os.walk | 一次系统调用获取 DirEntry | `with os.scandir(directory) as entries` | ✅ 一致 |
| 栈式递归 | list 模拟深度优先 | `stack = [self.root]` + while loop | ✅ 一致 |
| frozen dataclass + slots | 不可变 + 低内存 | `@dataclass(frozen=True, slots=True)` | ✅ 一致 |
| 目录也作为条目 | scan 结果含 is_dir=True | L91-94 目录入结果后入栈 | ✅ 一致 |
| 符号链接不追踪 | follow_symlinks=False | `entry.stat(follow_symlinks=False)` + `is_dir(follow_symlinks=False)` | ✅ 一致 |
| 每 1000 条让出 CPU | time.sleep(0) | L89-90 | ✅ 一致 |
| rel_path 统一 / | posix 分隔符 | `.as_posix()` | ✅ 一致 |

---

## 4. 代码质量

| 文件 | 行数 | 最长方法(行) | 类型注解 | docstring | 裸 print | 吞异常 |
|------|------|-------------|---------|-----------|---------|--------|
| src/core/comparator.py | 155 | `scan_iter` ~31行 | ✅ 全覆盖 | ✅ 全覆盖 | ❌ 无 | ❌ 无 |
| tests/unit/test_scanner.py | 203 | — | 部分 | — | ❌ 无 | ❌ 无 |

**方法长度明细**（src/core/comparator.py）：
- `__init__`: 4 行（L44-52）
- `scan`: 1 行（L63）— 委托给 scan_iter
- `scan_iter`: 22 行（L65-94）
- `_initial_visited_dirs`: 6 行（L96-102）
- `_iter_entries`: 8 行（L104-112）
- `_metadata_for_entry`: 15 行（L114-135）
- `_mark_visited`: 8 行（L137-148）
- `_inode_key`: 5 行（L150-155）

所有方法均远小于 50 行限制。

**异常处理**：
- `_iter_entries`: PermissionError + OSError → WARNING + 跳过 — 符合任务卡约定 ✅
- `_metadata_for_entry`: OSError → WARNING + return None — 符合任务卡约定 ✅
- `scan_iter`: root 不存在 → FileNotFoundError — 符合任务卡约定 ✅
- `_initial_visited_dirs`: OSError → WARNING + 返回空 set — 合理降级 ✅
- `_mark_visited`: OSError → WARNING + return False — 合理降级 ✅

---

## 5. 测试质量

- 用例数：12
- 覆盖范围：
  - 基本扫描（文件+目录+子目录）：1 用例
  - 100 文件 + 10 目录批量扫描：1 用例
  - 排除过滤（文件模式）：1 用例
  - posix 分隔符：1 用例
  - root 不存在：1 用例
  - scan_iter 与 scan 一致性：1 用例
  - 元数据值（size/mtime/is_dir/is_symlink）：1 用例
  - 目录排除模式：1 用例
  - frozen + slots 属性：1 用例
  - 隐藏文件属性位：1 用例
  - 符号链接识别 + 不追踪：1 用例
  - 权限错误跳过：1 用例
- 独立运行结果：**12 passed in 0.49s** ✅
- 任务卡 7 个验证用例全部覆盖，额外增加 5 个边界用例

---

## 6. 范围越界检查

| 变更文件 | 是否任务卡声明 | 说明 |
|---------|--------------|------|
| src/core/comparator.py | ✅ | 任务卡核心产出 |
| tests/unit/test_scanner.py | ✅ | 任务卡核心产出 |
| docs/code-map.md | ✅ | 任务卡第8节第10条要求 |
| tasks/2.2-scanner/ | ✅ | 工作目录 |
| PROGRESS.md | ✅ | 流程要求 |
| docs/auditor-instructions.md | ⚠️ | 速查卡流程优化，先前遗留 |
| docs/executor-instructions.md | ⚠️ | 速查卡流程优化，先前遗留 |
| docs/planner-instructions.md | ⚠️ | 速查卡流程优化，先前遗留 |

无越界变更。

---

## 7. 偏离与问题清单

### 阻塞性问题

无。

### 一般性问题

1. **test_scanner.py 使用 sys.path.insert 反模式**（L7）：与步骤 2.1 的 test_filter.py 同源问题（技术债务 D1）。`from src.core.comparator import ...` 可正常工作，此 hack 非必要。

### 改进建议

1. **`_mark_visited` 逻辑较复杂**（L145-148）：当 `key` 为空集（无 inode）时返回 `True`（允许入栈），当 `key` 非空且已访问时返回 `False`（阻止循环），逻辑正确但可读性可提升。当前实现功能正确，不影响审计结论。

---

## 8. 审计结论

**PASS** — 阻塞性问题 0，一般性问题 1（≤ 2 阈值）。

所有验收标准通过独立验证，接口签名与任务卡完全一致，关键决策正确实现，代码质量合格，测试覆盖充分，范围无越界。

---

## 9. 给执行者的具体修复建议

无需修复。一般性问题为技术债务 D1 同源，后续统一清理即可。
