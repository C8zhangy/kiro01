# 任务卡：2.1 排除过滤器

> 规划者：planner-window
> 创建时间：2026-05-18 19:46:05
> 任务卡版本：2.1-v1
> 对应开发步骤：docs/dev-steps/02-stage2-core-engine.md 步骤 2.1

---

## 1. 任务范围

**做什么**：
- 创建 `src/core/filter.py`，实现文件排除过滤器
- 创建 `tests/unit/test_filter.py`，覆盖所有验证用例

**不做什么**：
- 不集成到同步流程中（后续步骤的事）
- 不处理配置文件的读取（Config 已在 1.3 完成，filter 只接收 patterns 列表）
- 不做 GUI 排除规则编辑界面

---

## 2. 依赖检查

| 依赖步骤 | 需要的产出 | 实际接口 |
|---------|-----------|---------|
| 1.3 | `src/config.py` | `config.get("exclude.patterns") -> list[str]`（提供排除模式列表） |

注意：`ExcludeFilter` 本身不直接读 Config，它接收 `patterns: list[str]` 参数。由调用者从 Config 获取后传入。

---

## 3. 接口契约

**文件**：`src/core/filter.py`

```python
from pathlib import Path


class ExcludeFilter:
    """文件排除过滤器。

    判断给定文件路径是否匹配用户配置的排除模式。
    匹配则该文件应跳过同步。
    """

    def __init__(self, patterns: list[str]) -> None:
        """初始化过滤器。

        Args:
            patterns: 排除模式列表，支持两种格式：
                - 文件模式（如 '*.tmp', '~$*', 'Thumbs.db'）：匹配文件名
                - 目录模式（以 '/' 结尾，如 'node_modules/', '__pycache__/'）：
                  匹配路径中包含该目录名的所有文件
        """

    def is_excluded(self, file_path: Path, root: Path) -> bool:
        """判断文件是否应被排除。

        步骤：
        1. 计算 file_path 相对于 root 的相对路径
        2. 路径分隔符统一为 '/'（posix 风格）
        3. 对每个模式进行匹配：
           - 目录模式（结尾 /）：检查相对路径的任一段是否匹配（去掉尾 /）
           - 文件模式：对文件名（basename）进行 fnmatch
        4. Windows 大小写不敏感：匹配前统一 lower()

        Args:
            file_path: 文件的绝对路径
            root: 同步根目录（用于计算相对路径）

        Returns:
            True 表示应排除，False 表示不排除
        """

    def update_patterns(self, patterns: list[str]) -> None:
        """更新排除模式列表。

        调用后立即生效，下次 is_excluded 使用新模式。

        Args:
            patterns: 新的排除模式列表
        """
```

**异常约定**：
- `is_excluded()` 不抛异常；如果 file_path 不在 root 下，返回 False（不排除）
- `__init__` 和 `update_patterns` 不抛异常；空列表合法（不排除任何文件）

**匹配规则详细说明**：

| 模式 | 类型 | 匹配逻辑 |
|------|------|---------|
| `*.tmp` | 文件模式 | 文件名（basename）匹配 |
| `~$*` | 文件模式 | 文件名匹配 |
| `Thumbs.db` | 文件模式 | 文件名完全匹配（大小写不敏感） |
| `desktop.ini` | 文件模式 | 文件名完全匹配（大小写不敏感） |
| `node_modules/` | 目录模式 | 路径中任一目录段名称匹配 `node_modules` |
| `__pycache__/` | 目录模式 | 路径中任一目录段名称匹配 `__pycache__` |

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 使用 fnmatch 而非 re | `fnmatch.fnmatchcase` | 用户对 glob 模式更熟悉，与 .gitignore 风格一致 |
| 大小写统一 lower | Windows 文件系统不区分大小写 | 本项目仅 Windows 使用 |
| 目录模式以 / 结尾区分 | 约定俗成 | 与 .gitignore 行为一致，用户预期一致 |
| 匹配基于相对路径 | 排除绝对路径中的盘符干扰 | `D:\` 前缀不应影响匹配 |
| 路径分隔符统一为 / | `Path.as_posix()` | 匹配时不因 `\` 和 `/` 差异出错 |
| filter 不直接读 Config | 接收 list[str] 参数 | 解耦，测试方便，职责单一 |

---

## 5. 验收标准

- [ ] `src/core/filter.py` 存在，包含 `ExcludeFilter` 类（3 个方法）
- [ ] 所有公共方法有类型注解 + docstring
- [ ] `*.tmp` 匹配 `foo.tmp`，不匹配 `foo.tmpx`
- [ ] `*.tmp` 不匹配子目录名为 tmp 的情况（如 `tmp/file.txt`）
- [ ] `node_modules/` 匹配路径中含 `node_modules` 段的所有文件
- [ ] `~$*` 匹配 `~$report.docx`
- [ ] `Thumbs.db` 大小写不敏感匹配 `THUMBS.DB`、`thumbs.db`
- [ ] file_path 不在 root 下时返回 False
- [ ] 空 patterns 列表时所有文件都不排除
- [ ] `update_patterns` 后新模式立即生效
- [ ] 文件 ≤ 300 行，方法 ≤ 50 行
- [ ] 无裸 print
- [ ] `tests/unit/test_filter.py` 存在且 `pytest tests/unit/test_filter.py -v` 全绿

---

## 6. 验证用例

**用例 1：简单 glob 匹配**
```python
def test_simple_glob():
    f = ExcludeFilter(["*.tmp"])
    assert f.is_excluded(Path("D:/x/foo.tmp"), Path("D:/x"))
    assert not f.is_excluded(Path("D:/x/foo.txt"), Path("D:/x"))
    assert not f.is_excluded(Path("D:/x/foo.tmpx"), Path("D:/x"))
```

**用例 2：目录模式匹配**
```python
def test_directory_pattern():
    f = ExcludeFilter(["node_modules/"])
    assert f.is_excluded(Path("D:/proj/node_modules/sub/a.js"), Path("D:/proj"))
    assert f.is_excluded(Path("D:/proj/src/node_modules/pkg/x.js"), Path("D:/proj"))
    assert not f.is_excluded(Path("D:/proj/src/a.js"), Path("D:/proj"))
```

**用例 3：大小写不敏感**
```python
def test_case_insensitive():
    f = ExcludeFilter(["Thumbs.db"])
    assert f.is_excluded(Path("D:/x/THUMBS.DB"), Path("D:/x"))
    assert f.is_excluded(Path("D:/x/thumbs.db"), Path("D:/x"))
```

**用例 4：Office 临时文件**
```python
def test_office_temp():
    f = ExcludeFilter(["~$*"])
    assert f.is_excluded(Path("D:/x/~$report.docx"), Path("D:/x"))
    assert not f.is_excluded(Path("D:/x/report.docx"), Path("D:/x"))
```

**用例 5：空 patterns**
```python
def test_empty_patterns():
    f = ExcludeFilter([])
    assert not f.is_excluded(Path("D:/x/any.file"), Path("D:/x"))
```

**用例 6：file_path 不在 root 下**
```python
def test_path_outside_root():
    f = ExcludeFilter(["*.tmp"])
    assert not f.is_excluded(Path("E:/other/foo.tmp"), Path("D:/x"))
```

**用例 7：update_patterns 生效**
```python
def test_update_patterns():
    f = ExcludeFilter(["*.tmp"])
    assert f.is_excluded(Path("D:/x/foo.tmp"), Path("D:/x"))
    f.update_patterns(["*.log"])
    assert not f.is_excluded(Path("D:/x/foo.tmp"), Path("D:/x"))
    assert f.is_excluded(Path("D:/x/foo.log"), Path("D:/x"))
```

**用例 8：__pycache__ 目录模式**
```python
def test_pycache_pattern():
    f = ExcludeFilter(["__pycache__/"])
    assert f.is_excluded(Path("D:/proj/src/__pycache__/module.cpython-311.pyc"), Path("D:/proj"))
```

运行命令：`pytest tests/unit/test_filter.py -v`

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| fnmatch 默认区分大小写 | 使用 fnmatchcase + 预先 lower() |
| 目录模式 fnmatch 不直接支持 | 拆分路径段逐段匹配 |
| 相对路径计算时 root 和 file_path 不在同一驱动器 | is_excluded 捕获 ValueError 返回 False |
| 路径分隔符 `\` 在 Windows | 统一 as_posix() 转为 `/` |

---

## 8. 自检指南

1. 确认 `ExcludeFilter` 3 个方法签名与第 3 节一致
2. 确认目录模式（尾 /）和文件模式的区分逻辑
3. 确认 lower() 处理在匹配前执行
4. 确认 file_path 不在 root 下的防御处理
5. 跑 `pytest tests/unit/test_filter.py -v` 全绿
6. 文件行数检查
7. 更新 `docs/code-map.md`（新增 core/filter.py 模块）

---

## 9. 退回条件

以下情况执行者应退回：
- 对目录模式的匹配行为有分歧（当前已明确：路径任一段匹配即可）
- 对是否支持 `**` 递归 glob 有疑问（当前约定：不支持，只用 fnmatch 基础模式）
- 对 Linux 兼容性有疑问（当前约定：仅 Windows，统一 lower）
