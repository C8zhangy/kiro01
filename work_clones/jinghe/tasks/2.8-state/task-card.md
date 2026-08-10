# 任务卡：2.8 状态持久化

> 规划者：planner-window
> 创建时间：2026-05-18 23:48:47
> 任务卡版本：2.8-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.8

## 1. 任务范围

做：实现 `src/state.py`（3 个数据类 + `SyncState` 类）+ `tests/unit/test_state.py`。
不做：不集成到同步管理器（步骤 2.9）；不做跨版本迁移逻辑（仅留 `version` 字段占位）；不引入新依赖。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 1.2 | `get_state_path() -> Path` |
| 1.2.5 | `now_str() -> str` |

## 3. 接口契约

```python
from __future__ import annotations
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


STATE_VERSION: int = 1


@dataclass
class InProgressItem:
    """进行中的复制任务（用于断点续传）。"""
    src: str
    dst: str
    tmp: str
    size: int
    offset: int
    started: str  # YYYY-MM-DD HH:MM:SS


@dataclass
class FailedItem:
    """失败任务（用于重试）。"""
    src: str
    dst: str
    error: str
    retry_count: int
    next_retry: str  # YYYY-MM-DD HH:MM:SS


@dataclass
class PairState:
    """单个同步对的状态。"""
    folder_a: str
    folder_b: str
    initial_sync_done: bool = False
    last_full_scan: str = ""  # YYYY-MM-DD HH:MM:SS 或空
    in_progress: list[InProgressItem] = field(default_factory=list)
    pending_failed: list[FailedItem] = field(default_factory=list)


class SyncState:
    """同步状态持久化管理器。

    单文件 JSON 存储，原子写入，损坏自愈，节流异步保存。
    线程安全：内部使用 RLock 保护所有读写。
    """

    THROTTLE_SECONDS: float = 10.0  # save_async 节流窗口

    def __init__(self, path: Path) -> None:
        """
        Args: path: state.json 文件路径
        """

    def load(self) -> None:
        """加载状态文件。

        行为：
        - 文件不存在：初始化空状态
        - 文件损坏（非法 JSON）：备份为 .broken.YYYYMMDD_HHMMSS，初始化空状态，记 ERROR 日志
        """

    def save(self) -> None:
        """原子写入到磁盘（同步阻塞）。

        步骤：序列化 JSON → 写 .tmp → flush+fsync → os.replace
        中文路径需 ensure_ascii=False。

        Raises: OSError: 写入失败时
        """

    def save_async(self) -> None:
        """节流异步保存。

        THROTTLE_SECONDS 秒内多次调用合并为一次实际写盘。
        程序退出前调用方负责显式调用 save() flush。
        """

    def get_pair(self, pair_id: str) -> Optional[PairState]:
        """获取指定同步对的状态，不存在返回 None。"""

    def update_pair(self, pair_id: str, **fields: Any) -> None:
        """更新或创建同步对。

        若 pair_id 不存在，必须传入 folder_a 和 folder_b 两个字段；
        已存在则任意字段都可单独更新（folder_a / folder_b / initial_sync_done / last_full_scan）。

        Raises: ValueError: 创建新 pair 时缺 folder_a 或 folder_b
        """

    def add_in_progress(self, pair_id: str, item: InProgressItem) -> None:
        """追加一个进行中项。

        Raises: KeyError: pair_id 不存在
        """

    def remove_in_progress(self, pair_id: str, src: str) -> None:
        """按 src 移除进行中项；不存在是空操作。"""

    def update_offset(self, pair_id: str, src: str, offset: int) -> None:
        """更新断点续传偏移；pair 或 src 不存在是空操作。"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 单 JSON 文件 + 一把 RLock | 不分多文件、不细粒度锁 | 简单稳妥，本项目规模不需细粒度优化 | 锁要 RLock 不是 Lock（save 内部可能调 update_xxx） |
| save_async 实现 | `threading.Timer`，THROTTLE_SECONDS 内合并 | 高频更新（如 update_offset 每 chunk）不能每次写盘 | timer cancel 后必须再起一个；退出前要 flush |
| 损坏恢复 | 备份原文件为 `.broken.{filename_stamp()}` 后重置 | 保留用户数据供分析 | 不能直接覆盖，必须保留原始证据 |
| 原子写入 | .tmp + flush + fsync + os.replace | 中途断电不损坏 | os.replace 跨卷不原子（state.json 与 .tmp 同目录可保证同卷） |
| version 字段 | 写入 `version: 1`，目前不做迁移 | 为未来兼容留接口 | load 时若 version 不识别记 WARNING，按当前结构尽力解析 |
| 中文路径 JSON | `json.dumps(..., ensure_ascii=False)` 写入 | 中文路径不被转义 | 读取必须用 `encoding="utf-8"` |
| 数据类用 dataclass | 不用 Pydantic | 标准库无依赖 | JSON ↔ dataclass 转换需手写：`asdict` 序列化、构造时 `cls(**dict)` |

## 5. 验收标准

- [ ] `STATE_VERSION` 常量存在，值为 1
- [ ] 3 个数据类（`InProgressItem`、`FailedItem`、`PairState`）字段与第 3 节一致
- [ ] `SyncState` 7 个公共方法 + `THROTTLE_SECONDS` 类常量
- [ ] 所有公共方法有类型注解 + docstring
- [ ] 文件不存在时 `load()` 初始化为空状态，`get_pair("any")` 返回 None
- [ ] `update_pair("p1", folder_a="...", folder_b="...")` 后 `get_pair("p1")` 返回非 None
- [ ] `update_pair` 对已存在 pair 只传部分字段时不报错
- [ ] `update_pair` 创建新 pair 时缺 folder_a/folder_b 抛 ValueError
- [ ] save → 新 SyncState 实例 → load 后状态一致
- [ ] `add_in_progress` 后 save → load 验证 in_progress 列表正确
- [ ] `update_offset` 后 save → load 验证 offset 正确
- [ ] `remove_in_progress` 移除后 save → load 验证已被移除
- [ ] `add_in_progress` 对不存在 pair_id 抛 KeyError
- [ ] 损坏 JSON 文件 → load 不抛异常 → 原文件被备份为 `*.broken.*` → 状态重置为空
- [ ] save_async 100 次连续调用不立刻写盘；等待 > THROTTLE_SECONDS 后磁盘文件被更新一次
- [ ] 多线程并发 add_in_progress 100 次后总数为 100（无丢数据）
- [ ] 中文路径（如 "D:/工作/文档.txt"）写入 JSON 后读取无乱码
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行，无裸 print，无吞异常
- [ ] `pytest tests/unit/test_state.py -v` 全绿

## 6. 测试要点

- load 文件不存在 → get_pair 返回 None
- update_pair 新建 + save + 新实例 load + get_pair 字段一致
- update_pair 已存在 pair 只传 initial_sync_done=True → 其他字段保留
- update_pair 新建缺 folder_a → ValueError
- add_in_progress + update_offset(1024) + save + load → offset == 1024
- remove_in_progress + save + load → in_progress 不含该项
- add_in_progress 对不存在 pair → KeyError
- 写一个无效 JSON 到目标文件 → load 不抛异常 → tmp_path 下出现 *.broken.*
- save_async 在 1 秒内调用 100 次 → 立即检查文件 mtime 与初始相同（未写盘）；等 12 秒后 mtime 更新（写过一次）
- threading 启动 10 线程 × 各 add_in_progress 10 次 → in_progress 总数 100
- 中文路径写入：folder_a="D:/工作"，save+load 后 == "D:/工作"

注意：测试 save_async 节流时建议用较小的 THROTTLE_SECONDS（如 monkeypatch 改为 0.5s）以加快测试速度。
