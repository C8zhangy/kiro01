# 🔄 镜合 (JingHe) — 极速文件夹双向/镜像同步工具

<div align="center">

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D6.svg)](https://www.microsoft.com/windows)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**轻量、安全、高效的本地与移动存储设备文件镜像同步工具**

</div>

---

## ✨ 核心特性

- 🚀 **双向 / 单向镜像同步**：精准跟踪新增、修改与删除状态。
- 🔍 **智能哈希比对**：结合修改时间与 MD5/SHA256 哈希校验，避免误判与重复传输。
- 📊 **可视化日志与进度**：详细记录每一次同步文件清单，失败自动重试。
- 📦 **免安装绿色运行**：内置 PyInstaller 打包脚本，双击 `镜合.exe` 即可直接使用。

---

## ⚡ 快速使用

### 1. 下载即用 (推荐)
前往 [GitHub Releases](https://github.com/mountopjh/jinghe/releases) 下载最新版本的绿色单文件版 `镜合.exe`，无需配置 Python 环境。

### 2. 源码环境运行与二次开发
```bash
# 克隆仓库
git clone https://github.com/mountopjh/jinghe.git
cd jinghe

# 安装依赖
pip install -r requirements.txt

# 运行主程序
python src/main.py

# 如需自行打包为 Windows EXE
双击运行 build_exe.bat
```

---

## 📁 目录结构

```
jinghe/
├── src/             # 同步核心算法与 UI 源码
├── config/          # 配置文件（定义同步源目录与目标目录）
├── docs/            # 详细开发与架构文档
├── build_exe.bat    # Windows 一键打包脚本
├── 镜合.spec        # PyInstaller 编译配置文件
└── START_HERE.md    # 开发者引导说明
```

---

## 📄 License
MIT License © [mountopjh](https://github.com/mountopjh)
