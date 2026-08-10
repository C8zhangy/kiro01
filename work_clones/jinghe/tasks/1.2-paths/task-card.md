# 任务卡：1.2 路径工具与数据目录初始化

> 规划者：planner-window
> 创建时间：2026-05-18 18:25:10
> 任务卡版本：1.2-v1
> 对应开发步骤：docs/dev-steps/01-stage1-infrastructure.md 步骤 1.2

---

## 1. 任务范围

**做什么**：
- 创建 `src/utils/paths.py`，提供路径工具函数
- 创建 `tests/unit/test_paths.py`，覆盖所有验证用例

**不做什么**：
- 不创建配置文件本身（步骤 1.3 的事）
- 不处理同步状态逻辑（步骤 2.8 的事）
- 不实际读写 app.toml 或 sync_state.json（只提供路径）

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 状态 |
|---------|-----------|------|
| 1.1 | `src/utils/__init__.py` 存在 | 已完成（PASS） |

---

## 3. 接口契约

**文件**：`src/utils/paths.py`

```python
from pathlib import Path


def to_long_path(p: str | Path) -> str:
    """将路径转换为支持 >260 字符的 \\\\?\\ 前缀形式。

    规则：
    - 普通绝对路径 C:\\foo → \\\\?\\C:\\foo
    - UNC 路径 \\\\server\\share → \\\\?\\UNC\\server\\share
    - 已带 \\\\?\\ 前缀的路径原样返回
    - 相对路径先转绝对再添加前缀

    Args:
        p: 文件或目录路径

    Returns:
        带长路径前缀的字符串
    """


def get_app_data_dir() -> Path:
    """返回 %APPDATA%\\镜合\\，不存在则创建。

    回退逻辑：
    - 优先 os.environ['APPDATA']
    - 找不到时回退 Path.home() / 'AppData' / 'Roaming'

    Returns:
        数据根目录 Path 对象（已确保存在）
    """


def get_config_path() -> Path:
    """返回配置文件路径 %APPDATA%\\镜合\\config\\app.toml。

    注意：只返回路径，不创建文件，但会确保 config/ 目录存在。

    Returns:
        配置文件 Path 对象
    """


def get_log_dir() -> Path:
    """返回日志目录 %APPDATA%\\镜合\\logs\\，不存在则创建。

    Returns:
        日志目录 Path 对象（已确保存在）
    """


def get_state_path() -> Path:
    """返回同步状态文件路径 %APPDATA%\\镜合\\sync_state.json。

    注意：只返回路径，不创建文件。

    Returns:
        状态文件 Path 对象
    """


def normalize_path(p: str | Path) -> Path:
    """统一路径形式：去 \\\\?\\ 前缀、转绝对路径、resolve 符号链接。

    用途：内部比对和存储时使用统一形式。

    Args:
        p: 任意路径

    Returns:
        标准化后的绝对 Path 对象
    """
```

**异常约定**：
- 所有函数不抛出自定义异常
- `get_app_data_dir()` / `get_log_dir()` 中目录创建失败时让 `OSError` 自然上抛
- `to_long_path()` 接收空字符串时抛 `ValueError("路径不能为空")`

**常量**（模块级）：
```python
APP_NAME: str = "镜合"
LONG_PATH_PREFIX: str = "\\\\?\\"
UNC_LONG_PREFIX: str = "\\\\?\\UNC\\"
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 关键路径操作用字符串而非 pathlib | `to_long_path` 返回 str | pathlib 对 `\\?\` 前缀在不同 Python 版本行为不一致，字符串最可控 |
| `get_app_data_dir` 回退策略 | environ → Path.home() | 某些受限环境可能没有 APPDATA 变量 |
| 路径中用硬编码中文"镜合" | 字符串常量 `APP_NAME` | Windows 文件系统原生支持 Unicode，不需要转义 |
| `normalize_path` 去掉 `\\?\` 前缀 | 内部存储统一用标准形式 | 比对时需要统一形式，输出时再加前缀 |
| `to_long_path` 对相对路径先转绝对 | `os.path.abspath` 后再加前缀 | `\\?\` 前缀只对绝对路径有效 |

---

## 5. 验收标准

- [ ] `src/utils/paths.py` 存在，包含 6 个公共函数 + 3 个常量
- [ ] 所有公共函数有类型注解 + docstring
- [ ] `to_long_path('C:\\foo')` 返回 `'\\\\?\\C:\\foo'`
- [ ] `to_long_path('\\\\server\\share\\file')` 返回 `'\\\\?\\UNC\\server\\share\\file'`
- [ ] `to_long_path` 对已带 `\\?\` 前缀的路径不重复添加
- [ ] `to_long_path('')` 抛 `ValueError`
- [ ] `to_long_path` 对相对路径先转绝对再加前缀
- [ ] `get_app_data_dir()` 返回的目录实际存在
- [ ] `get_log_dir()` 返回的目录实际存在
- [ ] `get_config_path()` 返回路径以 `config/app.toml` 结尾，且 config/ 目录存在
- [ ] `get_state_path()` 返回路径以 `sync_state.json` 结尾
- [ ] `normalize_path` 能去掉 `\\?\` 前缀并返回绝对路径
- [ ] `tests/unit/test_paths.py` 存在且 `pytest tests/unit/test_paths.py -v` 全绿
- [ ] 文件 ≤ 300 行

---

## 6. 验证用例

**用例 1：普通路径长路径转换**
```python
def test_long_path_basic():
    assert to_long_path("C:\\foo\\bar") == "\\\\?\\C:\\foo\\bar"
```

**用例 2：UNC 路径转换**
```python
def test_long_path_unc():
    assert to_long_path("\\\\server\\share") == "\\\\?\\UNC\\server\\share"
```

**用例 3：幂等性**
```python
def test_long_path_idempotent():
    assert to_long_path("\\\\?\\C:\\foo") == "\\\\?\\C:\\foo"
```

**用例 4：空路径报错**
```python
def test_long_path_empty_raises():
    with pytest.raises(ValueError):
        to_long_path("")
```

**用例 5：相对路径先转绝对**
```python
def test_long_path_relative():
    result = to_long_path("foo\\bar")
    assert result.startswith("\\\\?\\")
    assert "foo\\bar" in result
```

**用例 6：数据目录创建**
```python
def test_app_data_dir_created():
    d = get_app_data_dir()
    assert d.exists() and d.is_dir()
    assert d.name == "镜合"
```

**用例 7：日志目录创建**
```python
def test_log_dir_created():
    d = get_log_dir()
    assert d.exists() and d.is_dir()
    assert d.name == "logs"
```

**用例 8：normalize 去前缀**
```python
def test_normalize_strips_prefix():
    result = normalize_path("\\\\?\\C:\\foo\\bar")
    assert not str(result).startswith("\\\\?\\")
    assert result.is_absolute()
```

运行命令：`pytest tests/unit/test_paths.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| 中文目录名在旧 cmd 显示乱码 | 不影响功能，仅显示问题 |
| `\\?\` 前缀必须配合绝对路径 | `to_long_path` 内部先调 `os.path.abspath` |
| 不同 Python 版本 pathlib 对 `\\?\` 行为差异 | `to_long_path` 用纯字符串操作，不走 pathlib |
| 测试会在真实 %APPDATA% 下创建目录 | 测试后可手动清理，或用 monkeypatch 替换环境变量 |

---

## 8. 自检指南

1. 确认 6 个函数全部实现且签名一致
2. 确认函数 ≤ 50 行、文件 ≤ 300 行
3. 确认无裸 print
4. 确认用 `os.path.abspath` 而非 `Path.resolve()`（后者可能触发网络路径查询）
5. 跑 `pytest tests/unit/test_paths.py -v` 全绿
6. 检查是否需要更新 `docs/code-map.md`（本步骤新增模块，需要更新）

---

## 9. 退回条件

以下情况执行者应退回：
- `get_app_data_dir()` 的回退逻辑不清楚（当前已明确：environ → Path.home()）
- `normalize_path` 对 UNC 路径的标准化行为不明确（当前约定：去前缀后保持 `\\server\share` 形式）
- 测试是否应该 mock %APPDATA%（当前约定：可选，真实创建也可接受）
