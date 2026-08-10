# 任务卡：1.1 项目骨架与目录创建

> 规划者：planner-window
> 创建时间：2026-05-18 18:09:10
> 任务卡版本：1.1-v1
> 对应开发步骤：docs/dev-steps/01-stage1-infrastructure.md 步骤 1.1

---

## 1. 任务范围

**做什么**：
- 创建标准 Python 项目目录结构（src、tests、assets）
- 创建 pyproject.toml 项目元数据文件
- 创建 .gitignore

**不做什么**：
- 不写任何业务逻辑代码
- 不配置构建工具（setuptools/flit 等）
- 不安装依赖
- 不创建虚拟环境

---

## 2. 依赖检查

无前置依赖（首个步骤）。

---

## 3. 接口契约

本步骤无代码接口，产出为纯目录结构。

**目录结构要求**：

```
src/
├── __init__.py          # 空文件
├── core/
│   └── __init__.py      # 空文件
├── gui/
│   └── __init__.py      # 空文件
└── utils/
    └── __init__.py      # 空文件
tests/
├── __init__.py          # 空文件
├── unit/
│   └── __init__.py      # 空文件
└── integration/
    └── __init__.py      # 空文件
assets/
├── icons/               # 空目录（放一个 .gitkeep）
└── anim/                # 空目录（放一个 .gitkeep）
.gitignore
pyproject.toml
```

**pyproject.toml 结构**：

```toml
[project]
name = "镜合"
version = "0.1.0"
requires-python = ">=3.11"
description = "双向文件夹同步工具"
dependencies = []

[tool.pytest.ini_options]
testpaths = ["tests"]
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| `__init__.py` 全部留空 | 空文件 | 避免循环依赖；后续各模块自行显式 import |
| assets 空目录保留方式 | `.gitkeep` 占位 | Git 不追踪空目录，需要占位文件 |
| 使用 pyproject.toml 而非 setup.py | pyproject.toml | PEP 621 标准；最终用 PyInstaller 打包不需要 setuptools 配置 |
| src 下设 core/gui/utils 三包 | 按职责分包 | core=同步引擎、gui=界面、utils=工具函数，边界清晰 |

---

## 5. 验收标准

- [ ] `src/__init__.py` 存在且为空
- [ ] `src/core/__init__.py` 存在且为空
- [ ] `src/gui/__init__.py` 存在且为空
- [ ] `src/utils/__init__.py` 存在且为空
- [ ] `tests/__init__.py` 存在且为空
- [ ] `tests/unit/__init__.py` 存在且为空
- [ ] `tests/integration/__init__.py` 存在且为空
- [ ] `assets/icons/` 目录存在（含 .gitkeep）
- [ ] `assets/anim/` 目录存在（含 .gitkeep）
- [ ] `.gitignore` 存在且包含 `__pycache__/`、`*.pyc`、`logs/`、`dist/`、`build/`、`*.spec`、`.venv/`
- [ ] `pyproject.toml` 存在，`name = "镜合"`，`requires-python = ">=3.11"`
- [ ] 执行验证命令输出 `ok`（见第 6 节）

---

## 6. 验证用例

**用例 1：导入验证**

```cmd
python -c "import sys; sys.path.insert(0, 'src'); import core, gui, utils; print('ok')"
```

- 预期输出：`ok`
- 失败原因：`__init__.py` 缺失或路径错误

**用例 2：.gitignore 内容检查**

```powershell
Select-String -Path ".gitignore" -Pattern "__pycache__"
```

- 预期：匹配到至少一行

**用例 3：pyproject.toml 格式检查**

```powershell
Select-String -Path "pyproject.toml" -Pattern 'name = "镜合"'
```

- 预期：匹配到一行

---

## 7. 风险与注意事项

| 风险 | 缓解 |
|------|------|
| `src/__init__.py` 里写了 `from .xxx import *` 导致后续循环依赖 | 验收标准明确要求为空 |
| 忘记创建 tests 子目录，后续 pytest 找不到 | 验收标准逐目录检查 |
| Windows 路径大小写不敏感导致导入歧义 | 目录全小写 |

---

## 8. 自检指南

执行者完成后自查：
1. 逐个确认上述验收标准 12 条
2. 确认没有额外创建任务范围外的文件
3. 确认所有 `__init__.py` 为空（0 字节或仅含注释行）
4. 跑一次用例 1 确认输出 ok

---

## 9. 退回条件

本步骤为首步且极其简单，以下情况执行者应退回：
- pyproject.toml 的具体字段要求不明确（当前已写明，不应发生）
- 对 src 目录是否应作为 package 还是 namespace package 有疑问
