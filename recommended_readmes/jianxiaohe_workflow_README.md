# 💼 监小盒 5.0 (JianXiaoHe) — 智能银行流水分析与清洗系统

<div align="center">

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-lightgrey.svg)]()

**专为金融合规、财务核对、司法审计打造的企业级银行流水自动化处理引擎**

</div>

---

## 🌟 核心痛点与解决方案

在日常财务审查与司法审计中，各大银行（工行、农行、建行、招行等）导出的流水格式千差万别，常常存在表头混乱、摘要混杂、资金穿透困难等问题。

**监小盒 5.0** 实现了全流程自动化：
1. **多银行模版智能适配**：自动识别各大银行流水表头，统一清洗至标准数据结构。
2. **多层级分类规则引擎**：内置个人 (`templates_personal.yaml`) 与企业 (`templates_corporate.yaml`) 精细化分类。
3. **资金穿透与对手方分析**：核心账户归集、大额/高频特征提取、抽丝剥茧还原资金动向。
4. **全自动审计报告生成**：一键导出结构化 Excel 数据透视表与分析报表。

---

## 🏗️ 系统架构

```
jianxiaohe_workflow/
├── src/                    # 核心处理引擎源码
├── prd_docs/               # PRD 需求与架构评审设计文档
├── templates_personal.yaml # 个人银行流水清洗规则配置
├── templates_corporate.yaml# 对公银行流水清洗规则配置
├── data/                   # 输入输出数据工作区
├── dist/                   # 编译发布包输出
├── build.bat               # Windows 一键编译与打包脚本
└── PROGRESS.md             # 迭代进度与版本规划记录
```

---

## 🚀 30 秒极速上手

### 方式一：源码运行
```bash
# 1. 克隆本仓库
git clone https://github.com/mountopjh/jianxiaohe_workflow.git
cd jianxiaohe_workflow

# 2. 安装 Python 依赖
pip install -r requirements.txt  # 或 poetry install

# 3. 运行处理程序
python src/main.py
```

### 方式二：Windows 一键运行/打包
直接双击根目录下的 `build.bat`，脚本将自动完成依赖检查、规则加载并生成可执行文件。

---

## ⚙️ 规则配置说明

可在根目录根据实际业务灵活调整分类规则 YAML 文件：
- `templates_personal.yaml`: 定义个人日常消费、转账、理财、借贷等关键词与权重。
- `templates_corporate.yaml`: 定义企业货款、税费、社保、往来款、资金池划拨等专业规则。

---

## 📄 开源协议

本项目采用 [MIT License](LICENSE) 开源。
