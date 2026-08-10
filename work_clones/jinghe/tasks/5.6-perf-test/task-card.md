# 任务卡：5.6 大文件与多文件压力测试

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-20 00:11:35
> 任务卡版本：5.6-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.6

## 1. 任务范围

做：
- 新增 `tests/perf/test_large_scale.py`（4 个压力测试场景）
- 新增 `tests/perf/conftest.py`（perf 专用 fixture：文件生成器、性能追踪）

不做：
- 不修改任何 src/ 代码（纯测试）
- 不要求 CI 通过（压力测试仅本地跑）
- 不做 USB 场景（5.7 覆盖）
- 不引入 psutil（用标准库 resource/time 即可）

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.9 | `SyncManager.start() / add_pair() / shutdown()` |
| 2.8 | `SyncState.get_pair(pair_id).initial_sync_done` |
| 2.5 | `Syncer.copy_file()` 支持大文件 |

## 3. 接口契约

无新公共接口。产出物是测试文件。

测试文件结构：
```python
"""tests/perf/test_large_scale.py — 大规模压力测试。

NOTE: 这些测试需要大磁盘空间（≥50GB）和较长时间（≤30分钟），
      默认被 pytest 标记为 @pytest.mark.perf 跳过，
      手动运行：pytest tests/perf/ -m perf --timeout=1800
"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| pytest 标记 | `@pytest.mark.perf` | 默认跳过，手动触发 | pyproject.toml 需注册 marker |
| 文件生成 | fixture + 批量 write_bytes | 简单快速 | 生成 10 万文件本身耗时，用并发加速 |
| 等待完成 | 轮询 initial_sync_done + timeout | 明确终止条件 | G5：不用 sleep 死等 |
| 清理 | fixture teardown `shutil.rmtree` | 不留垃圾 | 大目录删除也耗时，加 timeout |
| 性能记录 | 简单 print 到 stdout | pytest -s 可看 | 不引入额外依赖 |
| 大文件生成 | 稀疏文件或 seek+write 尾部 | 快速创建 5GB | 不真写 5GB 随机数据 |

## 4.1 易错点详解

### G5：测试等待不靠谱

```python
def wait_sync_done(mgr, pair_id, timeout=600):
    """等待首次同步完成，超时抛 TimeoutError。"""
    start = time.time()
    while time.time() - start < timeout:
        pair_state = mgr.state.get_pair(pair_id)
        if pair_state and pair_state.initial_sync_done:
            return time.time() - start
        time.sleep(2)
    raise TimeoutError(f"同步超时（{timeout}s），pair_id={pair_id}")
```

关键点：
- 返回耗时用于性能断言
- 超时抛异常而非静默失败
- sleep 间隔 2 秒（频繁查询浪费 CPU）

### G1：大文件生成不真写全量

```python
def create_sparse_file(path: Path, size_bytes: int) -> None:
    """创建指定大小的文件（seek 到尾部写 1 字节）。"""
    with open(path, "wb") as f:
        f.seek(size_bytes - 1)
        f.write(b"\x00")
```

关键点：
- Windows NTFS 支持稀疏文件，磁盘占用极小
- 用于测试大文件同步的吞吐量和续传
- 哈希校验时全部读取（验证完整性）

### G4：路径处理 — 批量生成

```python
def generate_files(root: Path, count: int, size: int = 1024) -> None:
    """批量生成测试文件（分 100 个子目录）。"""
    dirs_count = max(count // 100, 1)
    for i in range(count):
        sub = root / f"sub_{i % dirs_count:04d}"
        sub.mkdir(exist_ok=True)
        (sub / f"file_{i:06d}.bin").write_bytes(b"x" * size)
```

关键点：
- 分子目录避免单目录文件数过多（NTFS 性能下降）
- 文件名用数字编号，保证唯一

## 5. 验收标准

- [ ] `tests/perf/test_large_scale.py` 存在
- [ ] `tests/perf/conftest.py` 存在（fixture）
- [ ] `@pytest.mark.perf` 标记所有测试
- [ ] pyproject.toml 注册 `perf` marker
- [ ] 场景 1：十万小文件首次同步完成，断言 elapsed < 600s
- [ ] 场景 1：同步后 B 端文件数 == 100000
- [ ] 场景 2：5GB 文件同步完成，目标文件大小正确
- [ ] 场景 3：5000 文件批量创建后全部同步完成
- [ ] 场景 4：并发混合操作后 A/B 最终一致
- [ ] 所有测试有 fixture teardown 清理生成的文件
- [ ] 等待同步用 wait 轮询 + timeout，不用 sleep 死等
- [ ] 超时时打印当前状态（已同步文件数等）辅助调试
- [ ] 无裸 print（用 pytest 的 capsys 或 logging）
- [ ] 每个测试文件 ≤ 300 行
- [ ] pytest tests/perf/test_large_scale.py --co 能正确 collect（不实际运行）

## 6. 测试要点

- 场景 1: 生成 10 万 1KB 文件 → add_pair → wait_sync_done → 断言文件数
- 场景 2: 创建 5GB 稀疏文件 → copy_file → 断言目标大小 == 5GB
- 场景 3: 先同步空对 → 批量创建 5000 文件 → wait 全部同步 → 断言文件数
- 场景 4: 先同步 2000 文件 → 并发 create/delete/modify → wait 稳定 → 断言 A==B
- conftest: generate_files fixture 生成+清理
- conftest: create_sparse_file fixture
- marker: `pytest --co -m perf` 能 collect 到所有测试
