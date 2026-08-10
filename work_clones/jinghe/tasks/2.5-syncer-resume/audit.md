# 审计报告：2.5 同步执行器：分块续传与属性保留

> 审计员：auditor-window
> 审计时间：2026-05-18 22:16:00
> 任务卡版本：2.5-v1
> 审计结论：**PASS**
> REJECT 累计次数：0

---

## 1. 验收清单独立验证

| # | 验收标准 | 验证方法 | 结果 |
|---|---------|---------|------|
| 1 | `copy_file` 新增 `resume` 参数，默认 True | 读源码 L71: `resume: bool = True` | ✅ |
| 2 | 续传：stop → .镜合tmp 残留；resume=True → 从断点续传成功 | test_resume_basic：StopAfterFirstChunk → partial → resume → success | ✅ |
| 3 | .镜合tmp > src.size 时自动删除重来 | _prepare_resume L265-267, test_resume_invalid_tmp | ✅ |
| 4 | resume=False 删除残留从头 | _prepare_resume L259-261, test_resume_false | ✅ |
| 5 | `copy_symlink` 复制符号链接 | L114-131, test_copy_symlink（mock readlink/symlink） | ✅ |
| 6 | 隐藏文件复制后也是隐藏 | test_attrs_preserved：win32api 验证 | ✅ |
| 7 | 只读文件复制后也是只读 | shutil.copystat(follow_symlinks=False) | ✅ |
| 8 | 创建时间被保留（Windows） | test_creation_time_preserved | ✅ |
| 9 | `_verify` 正确时返回 True | test_verify_pass | ✅ |
| 10 | `_verify` size 不一致返回 False | test_verify_size_diff | ✅ |
| 11 | pywin32 不可用时不崩溃 | HAS_WIN32 标记 + test_no_pywin32_graceful | ✅ |
| 12 | syncer.py ≤ 300 行 | 268 行 + syncer_attrs.py 59 行（任务卡允许拆分） | ✅ |
| 13 | 方法 ≤ 50 行 | 最长 copy_file ~28 行 | ✅ |
| 14 | 无裸 print | 源码无 print | ✅ |
| 15 | pytest 全绿 | 独立运行 25 passed | ✅ |

## 2. 接口契约一致性

| 接口 | 任务卡签名 | 实际签名 | 一致？ |
|------|-----------|---------|--------|
| copy_file | `(src: Path, dst: Path, stop_flag: Optional[Event] = None, resume: bool = True) -> SyncResult` | 一致 | ✅ |
| copy_symlink | `(src: Path, dst: Path) -> SyncResult` | 一致 | ✅ |
| _copy_metadata | `(src: Path, dst: Path) -> None` | 一致（委托 syncer_attrs.copy_metadata） | ✅ |
| _verify | `(src: Path, dst: Path) -> bool` | 一致 | ✅ |

## 3. 关键决策实现验证

| 决策 | 预期 | 实际 | 一致？ |
|------|------|------|--------|
| 续传用 .镜合tmp 大小做 offset | seek(offset) + append | _prepare_resume L264, L89 mode="ab" | ✅ |
| offset > src.size 视为无效 | 删除重来 | L265-267: cleanup_tmp → return 0 | ✅ |
| 属性保留用 pywin32 | copystat + SetFileAttributes + SetFileTime | syncer_attrs.py 三步实现 | ✅ |
| pywin32 不可用 graceful | WARNING + 跳过 | HAS_WIN32 + L34-36 WARNING + return | ✅ |
| _verify 只做 size+mtime | 不做 hash | L238: st_size + abs(mtime) ≤ 2.0 | ✅ |
| resume 默认 True | 大文件友好 | L71 默认值 True | ✅ |

## 4. 代码质量

| 文件 | 行数 | 最长方法 | 类型注解 | docstring | 裸 print | 吞异常 |
|------|------|---------|---------|-----------|---------|--------|
| src/core/syncer.py | 268 | copy_file ~28行 | ✅ 全有 | ✅ 全有 | ❌无 | ❌无 |
| src/core/syncer_attrs.py | 59 | _copy_creation_time ~15行 | ✅ 全有 | ✅ 全有 | ❌无 | ❌无 |
| tests/unit/test_syncer.py | 238 | - | 部分 | - | ❌无 | ❌无 |

异常处理详情：
- copy_file：OSError → SyncResult(error=exc)，并清理 tmp
- copy_symlink：OSError → SyncResult(error=exc)
- syncer_attrs.copy_metadata：Exception → WARNING（graceful degradation）
- syncer_attrs._copy_creation_time：由 copy_metadata 的 try/except 保护

## 5. 测试质量

- 用例数：25（旧 16 + 新 9）
- 新增用例覆盖：续传基本流程、无效残留、resume=False、隐藏属性、创建时间、符号链接、verify 通过、verify 失败、pywin32 graceful
- 属性/创建时间测试使用 pytest.importorskip，无 pywin32 时自动跳过
- 符号链接测试使用 monkeypatch mock，避免权限依赖

## 6. 范围越界检查

| 变更 | 是否任务卡声明 | 说明 |
|------|--------------|------|
| 修改 src/core/syncer.py | ✅ | 任务卡产物 |
| 新增 src/core/syncer_attrs.py | ✅ | 任务卡第8节第8条允许的拆分 |
| 修改 tests/unit/test_syncer.py | ✅ | 任务卡产物 |
| 修改 pyproject.toml | ✅ | 任务卡第2节（pywin32 依赖） |
| 修改 docs/code-map.md | ✅ | 任务卡第8节第10条 |
| 修改 PROGRESS.md | ✅ | 流程文档 |
| 修改 docs/ 下3个速查卡 | ⚠️ | 遗留变更，非本步骤范围 |

## 7. 偏离与问题清单

### 阻塞性
无。

### 一般性
1. **docs/ 下 3 个速查卡遗留变更**：与步骤 2.5 无关的修改混入工作区，不影响功能正确性。
2. **test_syncer.py 使用 sys.path.insert 反模式**：与技术债务 D1 同源。
3. **copy_symlink 测试使用 mock 而非真实 symlink**：因 Windows 符号链接需要管理员权限，mock 合理但未验证真实场景。

### 改进建议
1. `_prepare_resume` 逻辑独立清晰（L258-268），可考虑未来续传时增加 src mtime 校验（检测源文件是否被修改）。

## 8. 审计结论

**PASS** — 阻塞性 0，一般性 3。

所有验收标准独立验证通过，接口契约完全一致，关键决策全部正确实现，代码质量合规（268+59 行，方法均 ≤ 50 行），测试覆盖充分（25 用例），模块拆分合理。

## 9. 给执行者的具体修复建议

无阻塞性问题，无需修复。
