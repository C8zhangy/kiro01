# 任务卡：5.6 大文件与多文件压力测试

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-20 00:19:00
> 任务卡版本：5.6-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.6

## 1. 任务范围

做：
- 新增 `tests/perf/test_large_scale.py`（压力测试：大文件续传、多文件首次同步、批量混合操作、内存稳定性）

不做：
- 不修改任何 src/ 代码（纯测试）
- 不做手动测试脚本（只写 pytest 可自动运行的用例）
- 不做真实 USB 硬件测试（5.7 覆盖）
- 不依赖 `psutil`（避免引入新依赖，用 `tracemalloc` + `resource` 替代）
- 不硬性断言绝对耗时（CI 环境波动大，只记录指标不卡死）

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.4 | `Syncer.copy_file(src, dst, stop_flag)` |
| 2.1 | `FolderScanner(root, exclude_filter).scan()` |
| 2.3 | `Comparator.diff(a_meta, b_meta)` |
| 2.9 | `SyncManager(config, state).start() / add_pair() / shutdown()` |
| 5.1 | `low_priority_context` / `_effective_workers` |
| 5.3 | `LoopGuard.mark / is_loop` |
| 5.4 | `ManagerRecoveryMixin.recover()` |

## 3. 接口契约

无新公共接口。产出物是测试文件。

测试文件结构：
```python
"""tests/perf/test_large_scale.py — 大文件与多文件压力测试。

测试场景：
- S1: 5GB 单文件续传（kill 后恢复）
- S2: 10000 小文件首次同步（精简版，CI 友好）
- S3: 批量混合操作（创建+删除+修改并发）
- S4: 长时间运行内存稳定性
"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 文件数量 | 10000 而非 100000 | CI 环境磁盘/时间有限 | 100000 需真实硬件测 |
| 耗时断言 | 记录但不硬性卡死 | CI 波动大 | 用 `pytest.mark.slow` 标记 |
| 大文件大小 | 100MB 而非 5GB | CI 空间限制 | 5GB 需手动测试 |
| 内存监控 | `tracemalloc` | 无需新依赖 | 只追踪 Python 堆，不含 OS 缓冲 |
| 续传测试 | 手动构造 tmp + state | 不依赖 kill 进程 | tmp 偏移需正确 |
| 测试隔离 | `tmp_path` + `autouse fixture` 清理 | 互不干扰 | 大文件 fixture teardown 可能慢 |

## 4.1 易错点详解

### G1：大文件续传必须手动构造 state

```python
def test_resume_large_file(tmp_path: Path) -> None:
    src = tmp_path / "src" / "big.bin"
    dst = tmp_path / "dst" / "big.bin"
    # 写入 100MB 源文件
    _write_sparse_file(src, 100 * 1024 * 1024)

    # 第一次复制，手动构造中途状态
    syncer = Syncer()
    result = syncer.copy_file(src, dst)  # 完整复制
    assert result.success

    # 模拟续传：删除目标，保留 tmp
    dst_tmp = Path(str(dst) + ".镜合tmp")
    dst.unlink()
    # 重新复制（Syncer._prepare_resume 会检测 tmp 自动续传）
    result2 = syncer.copy_file(src, dst, resume=True)
    assert result2.success
```

关键点：
- 不能 kill 进程（不可靠），手动构造 state
- `resume=True` 触发 `_prepare_resume`
- 验证目标文件完整（大小 + 头尾内容）

### G2：多文件首次同步用 SyncManager 完整流程

```python
def test_10k_files_first_sync(tmp_path: Path) -> None:
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir(); b.mkdir()
    # 生成 10000 个小文件
    for i in range(10000):
        sub = a / f"sub_{i // 100:04d}"
        sub.mkdir(exist_ok=True)
        (sub / f"file_{i:06d}.txt").write_bytes(b"x" * 64)

    config, state = _make_config_state(tmp_path)
    mgr = SyncManager(config, state)
    mgr.start()
    pair_id = mgr.add_pair(a, b)

    # 等待首次同步完成
    assert wait_until(lambda: mgr.get_pairs()[0].initial_sync_done, timeout=120)

    # 验证文件数
    actual = sum(1 for _ in b.rglob("*.txt"))
    assert actual == 10000

    mgr.shutdown()
```

关键点：
- 超时设 120s（10000 文件在 SSD 上应足够）
- `initial_sync_done` 标志位判断完成
- teardown 前 `mgr.shutdown()`

### G3：批量混合操作验证最终一致性

```python
def test_mixed_operations(tmp_path: Path) -> None:
    """同时创建+删除+修改，验证最终一致。"""
    # 先同步一次让 A/B 一致
    # 然后在 A 端：创建 100 个新文件、删除 50 个、修改 30 个
    # 等待同步稳定
    # 验证 B 端状态与 A 端一致
```

关键点：
- 用 `Syncer.copy_file` 逐个操作不够真实，应通过 watcher 触发
- "稳定"定义：连续 2 秒无新事件或 `initial_sync_done`
- 文件内容比较：只抽样校验（全量校验太慢）

## 5. 验收标准

- [ ] `tests/perf/test_large_scale.py` 存在
- [ ] S1: 100MB 文件续传成功，目标完整
- [ ] S2: 10000 小文件首次同步完成，文件数正确
- [ ] S3: 批量混合操作后 A/B 最终一致
- [ ] S4: 长时间运行（60s）内存不持续增长
- [ ] 所有测试用 `tmp_path` 隔离
- [ ] 等待用 `wait_until`，不用 `sleep` 死等
- [ ] 无裸 `print`
- [ ] 文件 ≤ 300 行
- [ ] pytest tests/perf/test_large_scale.py -v 全绿

## 6. 测试要点

- S1: 构造 100MB 源文件 → 完整复制 → 模拟续传 → 验证目标大小和内容
- S1: tmp 偏移 > src.size 时自动清理重来
- S2: 10000 文件（64B each）→ SyncManager 首次同步 → 文件数验证
- S2: 记录耗时但不硬性断言
- S3: 创建 100 + 删除 50 + 修改 30 → 等待稳定 → A/B 一致
- S4: 60s 内持续小修改 → tracemalloc 峰值不超基线 50MB
