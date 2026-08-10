# 任务卡：1.2.5 时间戳工具

> 规划者：planner-window
> 创建时间：2026-05-18 18:52:49
> 任务卡版本：1.2.5-v1
> 对应开发步骤：docs/dev-steps/01-stage1-infrastructure.md 步骤 1.2.5

---

## 1. 任务范围

**做什么**：
- 创建 `src/utils/timestamp.py`，提供项目统一的时间戳生成/解析函数
- 创建 `tests/unit/test_timestamp.py`，覆盖所有验证用例

**不做什么**：
- 不修改其他已有模块（后续步骤逐步迁移为调用 `now_str()`）
- 不处理时区转换（统一用本地时间）
- 不引入第三方时间库

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 状态 |
|---------|-----------|------|
| 1.1 | `src/utils/__init__.py` 存在 | 已完成（PASS） |

---

## 3. 接口契约

**文件**：`src/utils/timestamp.py`

```python
from datetime import datetime

# 常量
TS_FORMAT: str = "%Y-%m-%d %H:%M:%S"
TS_FORMAT_FILENAME: str = "%Y%m%d_%H%M%S"


def now_str() -> str:
    """返回当前本地时间的标准字符串。

    格式：YYYY-MM-DD HH:MM:SS（精确到秒，本地时间，不含时区标识）

    这是项目内生成"当前时间字符串"的唯一入口，
    禁止其他模块直接调用 datetime.now().strftime()。

    Returns:
        格式如 '2025-05-14 14:30:00' 的字符串
    """


def from_epoch(t: float) -> str:
    """将 Unix 时间戳（秒）转换为标准格式字符串。

    用途：将 os.stat().st_mtime 等系统时间转为可读字符串。
    使用本地时间（非 UTC）。

    Args:
        t: Unix 时间戳（float，秒）

    Returns:
        标准格式时间字符串

    Raises:
        ValueError: t 为负数时
        OSError: t 超出平台支持范围时
    """


def filename_stamp() -> str:
    """返回适合用作文件名的时间戳。

    格式：YYYYMMDD_HHMMSS（无空格、无冒号，Windows 安全）

    Returns:
        格式如 '20250514_143000' 的字符串
    """


def parse_str(s: str) -> datetime:
    """解析标准格式时间字符串为 datetime 对象。

    Args:
        s: 格式为 'YYYY-MM-DD HH:MM:SS' 的字符串

    Returns:
        对应的 datetime 对象（无时区信息）

    Raises:
        ValueError: 格式不匹配时
    """
```

**异常约定**：
- `from_epoch` 对负数 t 抛 `ValueError("时间戳不能为负数")`
- `parse_str` 对格式不符的输入抛 `ValueError`（由 `datetime.strptime` 自然抛出）
- 不静默返回 None

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 时区策略 | 本地时间，不带时区标识 | 用户场景为个人文件同步，看本地时间最直观 |
| `from_epoch` 用本地时间 | `datetime.fromtimestamp(t)` 而非 `utcfromtimestamp` | 与 `now_str()` 保持一致，都是本地时间 |
| `now_str` 作为唯一入口 | 禁止其他模块自行 strftime | 格式统一、易审计、改格式只需改一处 |
| 使用 `datetime` 模块 | 不用 `time.strftime` | `datetime` 更标准、类型更明确 |
| `from_epoch` 拒绝负数 | 抛 ValueError | 本项目不处理 1970 年以前的时间，负数一定是 bug |

---

## 5. 验收标准

- [ ] `src/utils/timestamp.py` 存在，包含 4 个公共函数 + 2 个常量
- [ ] 所有公共函数有类型注解 + docstring
- [ ] `now_str()` 返回格式严格匹配 `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$`
- [ ] 连续两次调用 `now_str()` 间隔 1 秒，结果不同
- [ ] `from_epoch(0)` 返回本地时间格式字符串（东八区为 `1970-01-01 08:00:00`）
- [ ] `from_epoch(-1)` 抛 `ValueError`
- [ ] `filename_stamp()` 返回格式匹配 `^\d{8}_\d{6}$`
- [ ] `parse_str(now_str())` 不抛异常，返回 datetime 对象
- [ ] `parse_str("bad")` 抛 `ValueError`
- [ ] `parse_str(now_str()).strftime(TS_FORMAT) == now_str()` 在同一秒内成立
- [ ] 文件 ≤ 300 行，函数 ≤ 50 行
- [ ] 无裸 print
- [ ] `tests/unit/test_timestamp.py` 存在且 `pytest tests/unit/test_timestamp.py -v` 全绿

---

## 6. 验证用例

**用例 1：now_str 格式**
```python
import re
from src.utils.timestamp import now_str

def test_now_str_format():
    s = now_str()
    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s)
```

**用例 2：from_epoch 已知值**
```python
from src.utils.timestamp import from_epoch

def test_from_epoch_known():
    # 2024-05-14 14:00:00 UTC = 2024-05-14 22:00:00 北京时间
    s = from_epoch(1715691600)
    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s)
```

**用例 3：from_epoch 负数报错**
```python
import pytest
from src.utils.timestamp import from_epoch

def test_from_epoch_negative():
    with pytest.raises(ValueError):
        from_epoch(-1)
```

**用例 4：filename_stamp 格式**
```python
import re
from src.utils.timestamp import filename_stamp

def test_filename_stamp_format():
    s = filename_stamp()
    assert re.match(r"^\d{8}_\d{6}$", s)
```

**用例 5：parse 往返一致**
```python
from src.utils.timestamp import now_str, parse_str, TS_FORMAT

def test_roundtrip():
    s = now_str()
    dt = parse_str(s)
    assert dt.strftime(TS_FORMAT) == s
```

**用例 6：parse 错误输入**
```python
import pytest
from src.utils.timestamp import parse_str

def test_parse_bad_input():
    with pytest.raises(ValueError):
        parse_str("not-a-date")
```

运行命令：`pytest tests/unit/test_timestamp.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| 测试环境时区不同导致 `from_epoch(0)` 断言失败 | 测试只验证格式，不硬编码具体时间值 |
| Windows 系统时钟精度可能导致 `now_str` 相邻两次相同 | 测试中间 sleep(1) |
| `datetime.fromtimestamp` 在 Windows 对负数抛 OSError | 在函数内先检查负数抛 ValueError，不让 OSError 泄露 |

---

## 8. 自检指南

1. 确认 4 个函数签名与第 3 节完全一致
2. 确认 `TS_FORMAT` 和 `TS_FORMAT_FILENAME` 作为模块级常量导出
3. 确认无 `import time` 的 `strftime` 调用
4. 确认 `from_epoch` 对负数的防御
5. 跑 `pytest tests/unit/test_timestamp.py -v` 全绿
6. 文件行数检查
7. 更新 `docs/code-map.md`（新增模块）

---

## 9. 退回条件

以下情况执行者应退回：
- 对 `from_epoch` 的时区行为有疑问（当前已明确：本地时间）
- 对 `from_epoch` 负数处理有分歧（当前已明确：抛 ValueError）
- 对是否需要支持毫秒精度有疑问（当前：不需要，精确到秒）
