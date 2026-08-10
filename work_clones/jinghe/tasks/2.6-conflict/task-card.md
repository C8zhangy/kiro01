# 任务卡：2.6 冲突处理器

> 规划者：planner-window
> 创建时间：2026-05-18 23:15:51
> 任务卡版本：2.6-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.6

## 1. 任务范围

做：实现 `src/core/conflict.py`（`Resolution` 枚举 + `ConflictInfo` 数据类 + `ConflictResolver` 类）+ `tests/unit/test_conflict.py`。
不做：不集成到同步管理器（步骤 2.9）；不做 GUI 弹窗（步骤 3.7）；不做线程同步原语本身（仅约定接口）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.2/2.3 | `FileMetadata(rel_path, size, mtime, is_dir, is_symlink, attributes)` |

## 3. 接口契约

```python
from __future__ import annotations
from enum import Enum
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from src.core.comparator import FileMetadata


class Resolution(Enum):
    """冲突决议结果。"""
    KEEP_A = "keep_a"
    KEEP_B = "keep_b"
    KEEP_BOTH = "keep_both"
    SKIP = "skip"


@dataclass
class ConflictInfo:
    """单个文件冲突上下文。

    Attributes:
        rel_path: 相对路径
        file_a / file_b: 双方绝对路径
        meta_a / meta_b: 双方元数据
        reason: 'both_modified' | 'same_mtime_diff_content' | 'type_conflict'
    """
    rel_path: str
    file_a: Path
    file_b: Path
    meta_a: FileMetadata
    meta_b: FileMetadata
    reason: str


class ConflictResolver:
    """冲突决议器。

    策略：'timestamp'（默认）按 mtime 较新者胜；'ask' 调用回调由用户决定。
    type_conflict 永远强制走 ask_callback（即使策略为 timestamp）。
    """

    VALID_STRATEGIES = ("timestamp", "ask")
    TIMESTAMP_TOLERANCE = 2.0  # 秒，与 Comparator.quick_equal 保持一致

    def __init__(
        self,
        strategy: str = "timestamp",
        ask_callback: Optional[Callable[[ConflictInfo], Resolution]] = None,
    ) -> None:
        """
        Args: strategy: 'timestamp' 或 'ask'；ask_callback: 用户决策回调
        Raises: ValueError: strategy 不在 VALID_STRATEGIES
        """

    def resolve(self, conflict: ConflictInfo) -> Resolution:
        """根据策略给出决议。

        Args: conflict: 冲突上下文
        Returns: Resolution 枚举值
        """

    def set_strategy(self, strategy: str) -> None:
        """切换策略，立即生效。

        Raises: ValueError: strategy 不在 VALID_STRATEGIES
        """
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| timestamp 平局回退 | callback 不为 None 时 ask；为 None 时 SKIP | 测试/CLI 场景无 callback 不能阻塞 | 平局判定用容差 ≤ 2 秒（与 quick_equal 一致），不是严格相等 |
| type_conflict 强制 ask | 无视 strategy 直接走 callback | 类型冲突无法用时间戳决断 | callback 为 None 时返回 SKIP，不要崩溃 |
| 决议日志 | 用 `logging.getLogger("sync")` 写入 | 业务事件入 sync.log（步骤 1.4 已建） | 不用 print；INFO 级别 |
| ask_callback 线程模型 | 任务卡仅约定签名，调用方负责线程安全 | 解耦：本步骤不做线程同步原语 | 上层（步骤 2.9）传入的 callback 必须自行处理 GUI 跨线程 |
| Resolution 用 Enum | 不用字符串常量 | 类型安全、IDE 自动补全 | 比较时用 `==`，不要用 `is` 跨进程比较 |

## 5. 验收标准

- [ ] `Resolution` 枚举有 4 个成员，值与第 3 节一致
- [ ] `ConflictInfo` 6 字段、类型注解完整
- [ ] `ConflictResolver` 3 个方法 + 类常量 `VALID_STRATEGIES`、`TIMESTAMP_TOLERANCE`
- [ ] 所有公共方法有类型注解 + 极简 docstring
- [ ] 构造时传入非法 strategy 抛 `ValueError`
- [ ] `set_strategy` 传入非法值抛 `ValueError`
- [ ] timestamp 策略下，A 较新（差 > 容差）→ KEEP_A；B 较新 → KEEP_B
- [ ] timestamp 策略下，平局 + callback=None → SKIP
- [ ] timestamp 策略下，平局 + callback 提供 → 调用 callback 一次
- [ ] ask 策略下任何冲突都调用 callback
- [ ] type_conflict 时无视策略走 callback；callback=None 时 SKIP
- [ ] `set_strategy("ask")` 后下次 resolve 走 ask
- [ ] 每次 resolve 在 sync logger 产出一条 INFO 日志（包含 rel_path、双方 mtime、决议）
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行，无裸 print，无吞异常
- [ ] `pytest tests/unit/test_conflict.py -v` 全绿

## 6. 测试要点

- `__init__`: strategy="bad" → ValueError
- `set_strategy`: "bad" → ValueError；"ask" → 后续 resolve 走 ask 路径
- timestamp + A.mtime 远大于 B → KEEP_A
- timestamp + B.mtime 远大于 A → KEEP_B
- timestamp + 平局（差 < 2 秒） + callback=None → SKIP
- timestamp + 平局 + callback 返回 KEEP_BOTH → KEEP_BOTH，callback 被调用一次
- ask + callback 返回 KEEP_A → KEEP_A
- ask + callback=None → SKIP（不崩溃）
- reason="type_conflict" + timestamp + callback → 走 callback（不按时间戳）
- reason="type_conflict" + callback=None → SKIP
- resolve 后 sync logger 有一条 INFO 记录
