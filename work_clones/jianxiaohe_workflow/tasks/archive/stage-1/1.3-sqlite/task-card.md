# 任务卡：1.3-sqlite SQLite初始化与原子写入
> 规划者：kiro-opus-4.6 | 时间：2026-05-23 23:06:10 | 版本：1.3-sqlite-v1
> 对应：docs/dev-steps 步骤 1.3

## 1. 任务范围

**做什么**：
- `sqlite_schema.py`：建 6 张表 + FTS5 虚拟表，WAL 模式，PRAGMA integrity_check
- `storage_init.py`：运行时目录 `00`~`04` 自建，启动备份 .db → .bak
- `atomic_writer.py`：.tmp → os.replace 原子写入协议
- 启动残留清理：扫描 .tmp 删除 + WARNING 日志

**不做什么**：
- 不实现表的 CRUD 业务逻辑
- 不实现 FTS5 搜索查询逻辑
- 不处理 UI 层弹窗（integrity_check 失败仅抛异常）

## 2. 依赖检查

| 依赖步骤 | 需要的接口 | 用途 |
|----------|-----------|------|
| 1.1 config_loader | `load_config() -> AppConfig` | 获取数据库路径、存储根目录等配置 |
| 1.2 logging_center | `get_logger(name: str) -> Logger` | 记录 WARNING/ERROR 日志 |

## 3. 接口契约

```python
# === bootstrap/sqlite_schema.py ===

def init_database(db_path: Path) -> sqlite3.Connection:
    """打开/创建数据库，启用WAL，建表，执行integrity_check。
    integrity_check失败抛 DatabaseCorruptionError。
    返回已就绪的Connection。"""
    ...

class DatabaseCorruptionError(Exception):
    """integrity_check 失败时抛出，调用方应拒绝启动。"""
    ...


# === bootstrap/storage_init.py ===

def ensure_storage_dirs(base_dir: Path) -> None:
    """确保 base_dir 及子目录 00~04 存在，不存在则创建。"""
    ...

def backup_database(db_path: Path) -> Path:
    """复制 db_path → db_path.with_suffix('.db.bak')，返回备份路径。"""
    ...

def cleanup_tmp_files(base_dir: Path) -> int:
    """扫描 base_dir 下所有 .tmp 文件并删除，每个记 WARNING。
    返回清理数量。"""
    ...


# === bootstrap/atomic_writer.py ===

class AtomicWriter:
    """原子文件写入器：写入 .tmp 临时文件，完成后 os.replace 到目标路径。"""

    def __init__(self, target_path: Path) -> None: ...

    def __enter__(self) -> BinaryIO:
        """打开 .tmp 文件用于写入。"""
        ...

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """无异常则 os.replace；有异常则删除 .tmp。"""
        ...
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 原子写入协议 | .tmp + os.replace | POSIX/Win 均保证原子替换 | Windows 上目标文件被占用时 os.replace 会失败 |
| WAL 模式时机 | 建表前启用 | 避免首次写入时 journal 模式锁表 | 多进程访问需确保都用 WAL |
| integrity_check 失败处理 | 抛异常拒绝启动 | 损坏数据库继续运行风险更大 | 需上层捕获并给用户明确提示 |
| 备份策略 | 启动时覆盖单一 .bak | 简单可靠，避免备份膨胀 | 若数据库已损坏则备份也是坏的——应在 integrity_check 通过后再备份 |
| .tmp 命名 | `{target}.{pid}.tmp` | 避免多实例冲突 | cleanup 需用通配符匹配 |

## 5. 验收标准

- [ ] 首次启动自动创建 6 张业务表 + FTS5 虚拟表
- [ ] `PRAGMA journal_mode` 返回 `wal`
- [ ] `PRAGMA integrity_check` 通过后正常返回 Connection
- [ ] integrity_check 注入失败时抛出 `DatabaseCorruptionError`
- [ ] 目录 `00`~`04` 首次启动自动创建
- [ ] 启动时 jianxiaohe.db 被备份为 jianxiaohe.db.bak
- [ ] AtomicWriter 正常写入后目标文件内容正确，.tmp 不残留
- [ ] AtomicWriter 写入中异常时 .tmp 被清理，目标文件不变
- [ ] 启动残留清理：存在 .tmp 时删除并输出 WARNING 日志
- [ ] 所有公开函数有类型注解

## 6. 测试要点

- 空目录首次初始化：表数量、WAL 模式验证
- integrity_check 失败模拟（损坏文件头）→ 异常抛出
- AtomicWriter 正常路径：写入→读取验证内容一致
- AtomicWriter 异常路径：写入中途 raise → .tmp 不存在、目标不变
- kill 进程模拟：残留 .tmp 文件 → 重启后 cleanup 清除并计数正确
- backup_database：备份文件存在且内容与源一致
- 目录已存在时 ensure_storage_dirs 幂等不报错
- 并发 AtomicWriter 写同一目标：后者覆盖前者，无损坏
