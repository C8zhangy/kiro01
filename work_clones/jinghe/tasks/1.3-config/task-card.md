# 任务卡：1.3 配置管理模块

> 规划者：planner-window
> 创建时间：2026-05-18 19:04:03
> 任务卡版本：1.3-v1
> 对应开发步骤：docs/dev-steps/01-stage1-infrastructure.md 步骤 1.3

---

## 1. 任务范围

**做什么**：
- 创建 `src/config.py`，实现 TOML 配置的加载、保存、点号路径访问、变更监听
- 创建 `tests/unit/test_config.py`，覆盖所有验证用例
- 需要引入第三方依赖 `tomli_w`（TOML 写入库）

**不做什么**：
- 不修改 `config/app.toml`（它是模板参考，不是运行时配置）
- 不实现日志系统（步骤 1.4 的事）
- 不做 Config 单例（由 main.py 持有唯一实例）
- 不处理 GUI 配置界面

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 1.2 | `src/utils/paths.py` 的 `get_config_path()` | `get_config_path() -> Path`，返回 `%APPDATA%\镜合\config\app.toml` |

**新增第三方依赖**：
- `tomli_w`：TOML 写入（Python 3.11 内置 `tomllib` 只能读不能写）
- 安装命令：`.venv/Scripts/pip install tomli_w`

---

## 3. 接口契约

**文件**：`src/config.py`

```python
from pathlib import Path
from typing import Any, Callable


def get_default_config() -> dict:
    """返回内嵌的默认配置字典。

    与 config/app.toml 模板保持同步。
    用于：配置文件不存在时创建、配置损坏时恢复。

    Returns:
        完整的默认配置字典（嵌套结构）
    """


class Config:
    """TOML 配置管理器。

    职责：加载、保存、点号路径访问、变更通知。
    不做单例，由 main.py 持有唯一实例。
    """

    def __init__(self, path: Path | None = None) -> None:
        """初始化配置管理器。

        Args:
            path: 配置文件路径。None 时使用 get_config_path() 默认路径。
        """

    def load(self) -> None:
        """加载配置文件。

        行为：
        - 文件不存在 → 写入默认配置并加载
        - 文件存在且有效 → 正常加载
        - 文件损坏（非法 TOML）→ 备份原文件为 .bak、写入默认配置、记录日志

        注意：损坏时的日志记录使用 logging 模块的 ERROR 级别。
        """

    def save(self) -> None:
        """原子保存配置到磁盘。

        步骤：
        1. 序列化为 TOML 字符串
        2. 写入 .tmp 临时文件
        3. os.replace 原子替换

        Raises:
            OSError: 写入失败时
        """

    def get(self, key: str, default: Any = None) -> Any:
        """通过点号路径获取配置值。

        Args:
            key: 点号分隔的路径，如 'sync.mode'、'logging.level'
            default: key 不存在时返回的默认值

        Returns:
            配置值，或 default
        """

    def set(self, key: str, value: Any) -> None:
        """设置配置值并持久化。

        步骤：
        1. 更新内存中的配置字典
        2. 调用 save() 持久化
        3. 通知注册了该 key 的监听器

        Args:
            key: 点号分隔的路径
            value: 要设置的值（必须是 TOML 支持的类型）
        """

    def on_change(self, key: str, callback: Callable[[Any], None]) -> None:
        """注册配置变更监听器。

        同一个 key 可注册多个监听器，按注册顺序调用。
        回调函数接收新值作为唯一参数。

        Args:
            key: 要监听的点号路径
            callback: 值变更时的回调函数
        """
```

**异常约定**：
- `load()` 不抛异常（损坏时自愈）
- `save()` 写入失败时让 `OSError` 自然上抛
- `get()` 路径不存在时返回 default，不抛异常
- `set()` 中 `save()` 失败时异常上抛（不吞）

**内部防护**：
- `set()` 通知监听器时加 `_notifying` 标记，防止回调中再次 `set` 同一 key 死循环
- 回调中 `set` 同一 key 时静默跳过通知（不抛异常）

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 读 TOML 用内置 `tomllib` | 不引入 `tomli` | Python 3.11+ 已内置，零依赖 |
| 写 TOML 用 `tomli_w` | 第三方库 | 内置没有写入能力，`tomli_w` 是配套标准库 |
| 原子写入策略 | .tmp + os.replace | 中途断电/崩溃不损坏原文件 |
| 损坏恢复策略 | 备份为 .bak + 重写默认 | 保留用户数据供手动恢复 |
| 不做单例 | Config 是普通类 | 测试友好，依赖注入清晰 |
| 监听器防递归 | `_notifying` 标记 | 回调中 set 同 key 不死循环 |
| 默认配置内嵌代码 | `get_default_config()` 函数 | 不依赖 config/app.toml 文件存在 |

---

## 5. 验收标准

- [ ] `src/config.py` 存在，包含 `Config` 类（5 个公共方法）+ `get_default_config()` 函数
- [ ] 所有公共方法和函数有类型注解 + docstring
- [ ] 配置文件不存在时，`load()` 自动创建默认配置文件并加载成功
- [ ] `config.get('sync.mode')` 返回 `"auto"`（默认值）
- [ ] `config.get('sync.nonexist', 'fallback')` 返回 `'fallback'`
- [ ] `config.set('sync.mode', 'manual')` 后重新 `load()` 仍得到 `'manual'`
- [ ] `on_change` 注册的回调在 `set` 时被调用，参数为新值
- [ ] 回调中再次 `set` 同一 key 不死循环
- [ ] 配置文件损坏（非法 TOML）时，`load()` 不抛异常，备份原文件为 .bak，重置为默认
- [ ] `save()` 使用原子写入（.tmp + os.replace）
- [ ] `.tmp` 残留不影响下次 `load()`
- [ ] `get_default_config()` 返回的字典包含 sync/paths/delete/logging/exclude 五个顶级 key
- [ ] 文件 ≤ 300 行，函数/方法 ≤ 50 行
- [ ] 无裸 print
- [ ] `tests/unit/test_config.py` 存在且 `pytest tests/unit/test_config.py -v` 全绿

---

## 6. 验证用例

**用例 1：默认配置创建**
```python
def test_default_creation(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    assert (tmp_path / "app.toml").exists()
    assert cfg.get("sync.mode") == "auto"
```

**用例 2：点号路径读写**
```python
def test_dot_path_get_set(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.set("sync.mode", "manual")
    cfg2 = Config(tmp_path / "app.toml")
    cfg2.load()
    assert cfg2.get("sync.mode") == "manual"
```

**用例 3：不存在的 key 返回 default**
```python
def test_get_missing_key(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    assert cfg.get("nonexist.key", "fallback") == "fallback"
```

**用例 4：监听器回调**
```python
def test_listener_called(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    called = []
    cfg.on_change("sync.mode", lambda v: called.append(v))
    cfg.set("sync.mode", "manual")
    assert called == ["manual"]
```

**用例 5：监听器防递归**
```python
def test_listener_no_recursion(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.on_change("sync.mode", lambda v: cfg.set("sync.mode", "loop"))
    cfg.set("sync.mode", "trigger")  # 不应死循环
    assert cfg.get("sync.mode") in ("trigger", "loop")  # 至少不崩溃
```

**用例 6：原子写入安全**
```python
def test_atomic_write_no_corruption(tmp_path):
    cfg = Config(tmp_path / "app.toml")
    cfg.load()
    cfg.set("sync.mode", "manual")
    # 验证没有 .tmp 残留
    assert not (tmp_path / "app.toml.tmp").exists()
    # 验证文件内容完整
    cfg2 = Config(tmp_path / "app.toml")
    cfg2.load()
    assert cfg2.get("sync.mode") == "manual"
```

**用例 7：损坏恢复**
```python
def test_corrupt_recovery(tmp_path):
    config_path = tmp_path / "app.toml"
    config_path.write_text("这不是有效的 TOML [[[", encoding="utf-8")
    cfg = Config(config_path)
    cfg.load()  # 不应抛异常
    assert cfg.get("sync.mode") == "auto"  # 恢复为默认
    assert (tmp_path / "app.toml.bak").exists()  # 原文件被备份
```

运行命令：`pytest tests/unit/test_config.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| `tomli_w` 写出时注释丢失 | 可接受，注释只在 config/app.toml 模板里，运行时配置不需注释 |
| 监听器回调中 set 同 key 死循环 | `_notifying` 标记保护 |
| TOML 不支持 None | 配置项用空字符串或省略字段表示"未设置" |
| 并发读写竞争 | 本项目单进程，不需要文件锁；原子写入保证读到完整文件 |
| `.tmp` 文件残留（崩溃后） | `load()` 忽略 .tmp，下次 `save()` 会覆盖 |

---

## 8. 自检指南

1. 确认 `Config` 类 5 个方法签名与第 3 节一致
2. 确认 `get_default_config()` 返回的字典与 `config/app.toml` 结构对齐
3. 确认原子写入实现（.tmp + os.replace，不是直接写）
4. 确认损坏恢复路径：备份 → 重写 → logging.error
5. 确认 `_notifying` 防递归机制
6. 跑 `pytest tests/unit/test_config.py -v` 全绿
7. 文件 ≤ 300 行检查
8. 无裸 print 检查
9. 更新 `docs/code-map.md`（新增 config.py 模块）

---

## 9. 退回条件

以下情况执行者应退回：
- `tomli_w` 安装策略不明确（当前已明确：.venv 内 pip install）
- 损坏恢复时的日志记录方式不清（当前已明确：logging.error，步骤 1.4 会建日志系统，此处先用标准 logging）
- `get_default_config()` 与 `config/app.toml` 的同步责任不清（当前约定：以代码中 `get_default_config()` 为准，app.toml 只是人类可读模板）
