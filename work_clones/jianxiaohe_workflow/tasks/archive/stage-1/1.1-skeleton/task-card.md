# 任务卡：1.1-skeleton 项目骨架与配置加载
> 规划者：kiro-opus-4.6 | 时间：2026-05-23 22:30:51 | 版本：1.1-skeleton-v1
> 对应：docs/dev-steps 步骤 1.1

---

## 1. 任务范围

**做什么：**
- 创建 `src/` 完整目录结构及所有子包 `__init__.py`
- 实现 `src/bootstrap/config_loader.py`：启动时只读加载 `config.toml` + `settings.toml`
- 配置文件不存在时自动生成默认模板（含空 `templates_*.yaml`）
- 创建 `src/app_entry_main.py` 入口骨架（仅初始化流程）

**不做什么：**
- 不实现任何业务逻辑（检索、识别、通知等）
- 不实现运行时配置热更新
- 不实现日志系统（后续步骤）

---

## 2. 依赖检查

| 依赖步骤 | 状态 | 需要的接口/产物 |
|----------|------|----------------|
| 无 | — | 首步骤，无前置依赖 |

---

## 3. 接口契约

```python
# src/bootstrap/config_loader.py

from dataclasses import dataclass
from pathlib import Path
from typing import Any

@dataclass(frozen=True)
class RetrievalConfig:
    """检索相关配置"""
    interval_seconds: int
    base_url: str
    timeout: int

@dataclass(frozen=True)
class SalaryRulesConfig:
    """工资识别安全规则（条件来自配置，不硬编码）"""
    keywords: list[str]
    min_amount: float

@dataclass(frozen=True)
class TraceConfig:
    """追溯配置"""
    enabled: bool
    retention_days: int

@dataclass(frozen=True)
class SettingsConfig:
    """settings.toml 完整映射"""
    retrieval: RetrievalConfig
    safety_rules_salary: SalaryRulesConfig
    trace: TraceConfig

@dataclass(frozen=True)
class AppConfig:
    """config.toml 完整映射"""
    app_name: str
    data_dir: Path
    log_level: str

@dataclass(frozen=True)
class LoadedConfig:
    """配置加载结果（不可变）"""
    app: AppConfig
    settings: SettingsConfig


def load_config(config_dir: Path | None = None) -> LoadedConfig:
    """
    只读加载 config.toml + settings.toml。
    文件不存在时自动生成默认模板。
    """
    ...


def _ensure_default_files(config_dir: Path) -> None:
    """缺失文件时生成默认模板（含 templates_*.yaml）。"""
    ...
```

```python
# src/app_entry_main.py

def main() -> None:
    """应用入口：加载配置 → 打印就绪信息 → 退出。"""
    ...

if __name__ == "__main__":
    main()
```

---

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 配置解析库 | `tomllib`(3.11+) | 标准库无额外依赖 | Python < 3.11 需 `tomli` |
| 配置对象可变性 | `frozen=True` dataclass | FR-CFG-02 只读语义 | 嵌套 list/dict 仍可变，需深冻结或约定 |
| 业务词存放 | 全部在 settings.toml | HR-9 不硬编码 | 新增业务词需同步更新默认模板 |
| 默认模板生成时机 | 启动时检测缺失即生成 | FR-CFG-05 | 不可覆盖已有文件 |
| config_dir 定位 | 项目根 / 可通过参数覆盖 | 便于测试 | 相对路径在不同 cwd 下行为不同 |

---

## 5. 验收标准

- [ ] `src/` 下存在以下子包：`bootstrap/`, `core/`, `services/`, `models/`, `utils/`（各含 `__init__.py`）
- [ ] 执行 `python src/app_entry_main.py` 正常退出（exit code 0）
- [ ] 首次运行时，缺失 `config.toml` 自动生成包含 `app_name`/`data_dir`/`log_level` 的默认文件
- [ ] 首次运行时，缺失 `settings.toml` 自动生成包含 `[retrieval]`/`[safety_rules.salary]`/`[trace]` 节的默认文件
- [ ] 首次运行时，自动生成空 `templates_*.yaml` 占位文件
- [ ] `load_config()` 返回 `LoadedConfig` 强类型对象，字段可通过 `.` 访问
- [ ] `LoadedConfig` 及子对象为不可变（frozen dataclass）
- [ ] `settings.toml` 中工资识别关键词/金额阈值无硬编码于 Python 源码中
- [ ] 已存在的配置文件不被覆盖

---

## 6. 测试要点

- 全新目录下运行 → 所有默认文件生成且内容合法
- config.toml 存在但 settings.toml 缺失 → 仅生成 settings.toml
- 配置值正确映射到 dataclass 字段（类型、嵌套）
- config_dir 参数为 None 时使用项目根目录
- toml 格式错误时抛出明确异常（非 KeyError）
- frozen dataclass 赋值触发 FrozenInstanceError
