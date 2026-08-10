# 📱 wechat-file-sync — 微信文件传输助手与文章本地归档器

<div align="center">

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)]()
[![Status](https://img.shields.io/badge/Status-Incubating-orange.svg)]()
[![Privacy](https://img.shields.io/badge/Data-100%25%20Local-green.svg)]()
[![License](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)

**将微信传输助手中的文件、图片、聊天记录及链接的公众号文章全自动下载到本地分类归档**

</div>

---

## 🎯 解决的核心痛点

1. 微信文件过期失效，重要文件无法找回；
2. 传输助手中的各类杂乱资料（文档、图片、音视频、链接）难以检索分类；
3. 优质微信公众号文章被删除或封禁导致知识资产丢失。

---

## 🚀 规划功能特性 (Features & Roadmap)

- [x] **本地私密性保证**：完全在本地机器运行，不上传任何第三方服务器。
- [ ] **多类型文件自动分类**：按文件扩展名、发送时间自动归类至 `documents/`, `images/`, `videos/` 等。
- [ ] **公众号文章离线抓取**：自动抓取链接内容并转为 Markdown / HTML 离线文档与高清配图。
- [ ] **本地全文检索**：支持对聊天记录和已归档文档内容进行拼音与全文模糊搜索。

---

## 💻 快速开始

```bash
# 1. 克隆仓库
git clone https://github.com/mountopjh/wechat-file-sync.git
cd wechat-file-sync

# 2. 安装依赖
pip install -r requirements.txt

# 3. 运行同步服务
python main.py
```

---

## 📄 License
MIT License
