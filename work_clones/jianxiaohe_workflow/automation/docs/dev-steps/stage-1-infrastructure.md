# Stage 1：基础设施（Infrastructure）

> 目标：项目骨架搭建完成，exe 可启动，核心基建模块就绪
> 预计周期：W1
> PRD 对应：§13.2 源码目录 + §6.10 FR-STOR + §6.11 FR-CFG + §6.13 FR-LOG + §6.2 FR-LIFE + §6.16 FR-SEC

---

## 步骤 1.1 项目骨架与配置加载

**范围**：
- 创建完整源码目录结构（src/ 及所有子包）
- 实现 `bootstrap/config_loader.py`：启动时只读加载 config.toml + settings.toml
- 配置文件不存在时自动生成默认模板（FR-CFG-05）
- 空 templates_*.yaml 文件生成（FR-CFG-05）
- `app_entry_main.py` 入口骨架（仅初始化流程，不含业务）

**验收要点**：
- 执行 `python src/app_entry_main.py` 不报错退出
- 缺失 config.toml 时自动生成默认文件
- config_loader 返回强类型配置对象
- settings.toml 含 `[retrieval]` / `[safety_rules.salary]` / `[trace]` 等节

**依赖**：无（首步骤）

**关键约束**：
- HR-9：代码不硬编码任何业务词，工资识别条件在 settings.toml
- FR-CFG-02：启动只读加载

---

## 步骤 1.2 日志系统

**范围**：
- 实现 `bootstrap/logging_center.py`
- QueueHandler + 独立日志线程（FR-LOG-07）
- 物理日志：`00 运行日志/System_Log_YYYYMMDD.txt`，TimedRotatingFileHandler（FR-LOG-01）
- 日志格式：`YYYY-MM-DD HH:MM:SS | 模块名 | 级别 | 消息`（FR-LOG-05）
- 禁裸 print（FR-LOG-06）：提供 lint 规则或约定
- 队列满丢弃最旧+计数（FR-LOG-07）

**验收要点**：
- 多线程并发写日志无丢失无阻塞
- 日志文件按天轮转
- 时间精确到秒（FR-LOG-09）
- ERROR 级别含 task_id/file/row_index/函数名/堆栈（FR-LOG-02）

**依赖**：1.1（config_loader 提供日志路径配置）

---

## 步骤 1.3 SQLite 初始化与原子写入

**范围**：
- 实现 `bootstrap/sqlite_schema.py`：建表（§11 完整 DDL）
- 实现 `bootstrap/storage_init.py`：运行时目录自建（FR-STOR-01）
- 实现 `bootstrap/atomic_writer.py`：.tmp → os.replace 原子协议（HR-4 / FR-STOR-05）
- 启动时 `PRAGMA integrity_check`（FR-SEC-05）
- 启动时备份 jianxiaohe.db → .bak（FR-STOR-11）
- 启动残留清理：扫描 .tmp 文件删除 + WARNING（FR-STOR-09）
- WAL 模式启用

**验收要点**：
- 首次启动自动创建 6 张表 + FTS5 虚拟表
- integrity_check 失败时拒绝启动（抛异常或弹窗）
- .tmp 写入中途断电模拟（kill 进程）后，重启能清理残留
- 目录 `00`~`04` 自动创建

**依赖**：1.1, 1.2

---

## 步骤 1.4 单例 Mutex 与文件占用检测

**范围**：
- 实现 `bootstrap/mutex_guard.py`：Windows 命名 Mutex + UI 层互斥锁（FR-LIFE-04）
- 第二进程 → Win32 MessageBoxW 中文模态弹窗（FR-UI-08 / HR-6）
- 实现 `bootstrap/file_lock_probe.py`：pywin32 句柄检测文件占用（FR-STOR-06）
- 磁盘空间校验：写入前检查剩余 ≥ 源文件 × 3（FR-STOR-10）

**验收要点**：
- 同时启动两个进程，第二个弹中文 MessageBox 后退出
- 文件被 Excel 占用时，file_lock_probe 返回 True
- 磁盘空间不足时抛明确异常

**依赖**：1.1, 1.2

---
