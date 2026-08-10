# FileToFile — 项目导航

## 项目是什么

Windows 双文件夹双向实时同步工具。用户指定两个文件夹，任何一边的文件变动自动同步到另一边。

## 核心特性

- 双向同步：A→B 和 B→A 任意方向变动都触发
- 两种模式：实时自动同步（默认） / 手动触发同步
- 冲突处理：时间戳优先（默认） / 用户选择模式
- 轻量 GUI：tkinter，极简主义
- 打包分发：PyInstaller 打包为 exe

## 技术栈

- Python 3.11+
- GUI：tkinter（内置，零依赖）
- 文件监控：watchdog（成熟的跨平台文件系统事件监控库）
- 打包：PyInstaller
- 配置：TOML（Python 3.11 内置 tomllib）

## 数据量级

- 峰值：十万文件 / 几十 GB
- 日常：增量更新，变动量小

## 目录结构

```
FileToFile/
├── .kiro/steering/          # AI 规则体系
│   ├── global-rules.md      # 全局规则（始终加载）
│   └── coding-standards.md  # 编码规范（改代码时加载）
├── config/                  # 配置文件
│   └── app.toml             # 应用配置
├── docs/                    # 项目文档
│   ├── PROJECT.md           # 本文件 — 项目导航
│   └── code-map.md          # 代码地图
├── src/                     # 源码
│   └── （待开发）
├── tests/                   # 测试
├── logs/                    # 运行日志（gitignore）
├── CHANGELOG.md             # 变更记录
└── requirements.txt         # 依赖清单
```

## 查什么去哪

| 想了解 | 去看 |
|--------|------|
| 项目概况、目录结构 | docs/PROJECT.md（本文件） |
| 模块职责、数据流 | docs/code-map.md |
| AI 协作规则 | .kiro/steering/ |
| 应用配置 | config/app.toml |
| 变更历史 | CHANGELOG.md |
