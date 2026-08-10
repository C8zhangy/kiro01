审计完成。结果：

**CONDITIONAL_PASS** — 阻塞性 0 项，一般性 3 项（>2 阈值）

一般性问题：
- G-1: `write_sidecar_xlsx` 函数体 ~83 行，超过 50 行限制
- G-2: `_CF_RULES` 定义了 font_hex 但未使用，条件格式缺少字体色
- G-3: `_md5_file` 为死代码

已完成：
- `tasks/4.1-sidecar-xlsx/audit.md` 已写入
- `tasks/4.1-sidecar-xlsx/status.md` 已更新为 `done`
- `automation/docs/code-map.md` 已追加 sidecar_xlsx_writer 模块
- `PROGRESS.md` 已追加技术债务
