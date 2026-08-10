# 任务卡：2.7 文件监控器（watchdog 封装）

> 规划者：planner-window
> 创建时间：2026-05-18 23:33:30
> 任务卡版本：2.7-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.7

## 1. 任务范围

做：实现 `src/core/watcher.py`（`FileEvent` 数据类 + `FolderWatcher` 类）+ `tests/unit/test_watcher.py`；安装第三方依赖 `watchdog`。
不做：不做事件去抖动（步骤 5.2）；不做回环检测（步骤 5.3）；不集成到同步管理器（步骤 2.9）。

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 2.1 | `ExcludeFilter(patterns)`, `is_excluded(file_path: Path, root: Path) -> bool` |

新增第三方依赖：
- `watchdog`：跨平台文件监控
- 安装：`.venv/Scripts/pip install watchdog`

## 3. 接口契约

```python
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from src.core.filter import ExcludeFilter


@dataclass(frozen=True, slots=True)
class FileEvent:
    """统一文件事件。

    Attributes:
        type: 'created' | 'modified' | 'deleted' | 'moved'
        src_path: 事件源绝对路径
        dest_path: moved 时的新路径，其他事件为 None
        is_directory: 是否为目录事件
        timestamp: Unix 时间戳（秒，float）
        source_id: 监控源标识（用于多 watcher 场景区分来源）
    """
    type: str
    src_path: Path
    dest_path: Optional[Path]
    is_directory: bool
    timestamp: float
    source_id: str


class FolderWatcher:
    """目录递归监控器，封装 watchdog。

    支持暂停/恢复（用于回环防护场景）。
    暂停期间事件直接丢弃，不入队列、不回调。
    """

    JOIN_TIMEOUT: float = 5.0  # stop 时等待 observer join 的秒数

    def __init__(
        self,
        root: Path,
        source_id: str,
        callback: Callable[[FileEvent], None],
        exclude_filter: ExcludeFilter,
    ) -> None:
        """
        Args:
            root: 监控根目录（绝对路径，不带 \\\\?\\ 前缀）
            source_id: 标识符，会写入每个 FileEvent
            callback: 事件回调（在 watchdog 线程中调用）
            exclude_filter: 排除过滤器
        """

    def start(self) -> None:
        """启动监控（recursive=True）。

        Raises: RuntimeError: 已 start 又再次 start
        """

    def stop(self) -> None:
        """停止监控并 join observer 线程（超时 JOIN_TIMEOUT）。

        超时未退出 → 记 WARNING 强制返回，不抛异常。
        重复 stop 是空操作（幂等）。
        """

    def pause(self) -> None:
        """暂停事件分发。再次调用是空操作（幂等）。"""

    def resume(self) -> None:
        """恢复事件分发。未 pause 时调用是空操作。"""

    def is_paused(self) -> bool:
        """当前是否处于暂停状态。"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 用 watchdog | 不自己写 ReadDirectoryChangesW | 跨平台、维护活跃、社区稳 | watchdog 不支持 `\\?\` 前缀路径，root 必须是普通绝对路径 |
| pause 实现 | `threading.Event` + handler 内检查 | 比 stop/start observer 开销小 | 不要用 `Observer.unschedule_all()`，会丢失内部状态 |
| 排除过滤在 handler 内做 | 在转 FileEvent 前判断 | 不浪费下游资源（callback 不被无效事件惊动） | 目录事件也要过滤（防止排除目录的子文件事件漏掉） |
| FileEvent 用 frozen+slots dataclass | 不可变 + 低内存 | 高频事件对象 | 字段变更需慎重；moved 时 dest_path 不能为 None 之外的值若 type≠moved |
| stop 超时不抛异常 | 记 WARNING 强制返回 | 上层可继续清理 | 测试中要等 stop 完成再断言文件状态 |
| timestamp 字段 | 事件构造时 `time.time()`，不用 watchdog 内部时间 | 统一时间源，便于跨 watcher 排序 | 不要写死 0.0 |
| 中文路径日志 | 用 `repr(path)` | 避免编码异常 | f-string 直接打印中文 path 在某些 console 编码下会异常 |

## 5. 验收标准

- [ ] `FileEvent` 6 字段，`frozen=True, slots=True`
- [ ] `FolderWatcher` 5 个公共方法 + `JOIN_TIMEOUT` 类常量
- [ ] 所有公共方法有类型注解 + 极简 docstring
- [ ] 创建文件触发 `created` 事件
- [ ] 修改文件触发 `modified` 事件
- [ ] 删除文件触发 `deleted` 事件
- [ ] 重命名文件触发 `moved` 事件，dest_path 不为 None
- [ ] 子目录内的文件事件也被捕获（recursive=True 生效）
- [ ] 排除模式（如 `*.tmp`）匹配的事件不回调
- [ ] `pause()` 后期间事件不回调；`resume()` 后恢复
- [ ] `is_paused()` 返回当前状态
- [ ] 重复 `start()` 抛 RuntimeError；重复 `stop()` 不抛异常
- [ ] `stop()` 后 observer 线程退出
- [ ] FileEvent.source_id 与构造参数一致
- [ ] FileEvent.timestamp 是合理的近似当前时间
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行，无裸 print，无吞异常
- [ ] `pytest tests/unit/test_watcher.py -v` 全绿

## 6. 测试要点

- created：写新文件 → 收到 created 事件，src_path.name 正确
- modified：写已有文件 → 收到 modified
- deleted：删除文件 → 收到 deleted
- moved：os.rename → 收到 moved，dest_path 正确
- 子目录事件：tmp_path/sub/x.txt 创建也被捕获
- 排除生效：*.tmp 不触发，*.txt 触发
- pause：pause 后写文件 → 0 事件；resume 后写文件 → 收到事件
- is_paused：pause 后返回 True，resume 后返回 False
- 重复 start：第二次 → RuntimeError
- 重复 stop：第二次 → 不抛异常
- source_id：构造时 "A"，事件中 source_id == "A"

注意：watchdog 事件是异步的，测试中需要 `time.sleep(1~2)` 等事件传递；建议用辅助函数 `wait_for_events(events, count, timeout=5)` 轮询。
