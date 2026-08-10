# Stage 2：IO 层与特征工程（IO Layer & Feature Engineering）

> 目标：Excel 导入能正确识别工作表/列/户类，并提取全部特征
> 预计周期：W2
> PRD 对应：§4.1 输入定义 + §6.3 FR-FEAT + §6.4 FR-KIND + §6.8 FR-DEDUP

---

## 步骤 2.1 Excel 读取与工作表识别

**范围**：
- 实现 `io_layer/excel_reader.py`：openpyxl 读取 .xlsx
- 实现 `io_layer/sheet_identifier.py`：
  - 分类打标模式：找含 `*交易类型` 列标题且内容为空的工作表（§4.1.2）
  - 样本入库模式：找含 `*交易类型` 列标题的工作表（允许非空）
  - 0 个目标表 → 拒绝；1 个 → 选定；多个 → 拒绝
- 数据起始行识别：前 5 行内自动定位（§4.1.3）
- 文件格式校验：仅 .xlsx；数据行 = 0 弹窗；≥ 50 万行拒绝（NFR-PERF-04）
- 文件名姓名抽取（§4.1.1）

**验收要点**：
- 正确识别含 `*交易类型` 的工作表
- 多工作表 Excel 中精确定位目标表
- 数据起始行在第 1-5 行内均可识别
- 非 .xlsx 文件拒绝
- 50 万行以上弹窗拒绝

**依赖**：1.1, 1.2, 1.3

---

## 步骤 2.2 列识别与锚定

**范围**：
- 实现 `io_layer/column_identifier.py`：
  - 锚定列精确匹配（§4.1.5）：`*交易类型`、`*交易信息`、`银行`、`交易对方名称`
  - 辅助列：姓名/名称/单位/账户名/户名
  - 数据指纹识别（§4.1.4）：账号、流水号、日期、收入、支出、余额
  - 多候选列冲突：置信度排序取最高；< 0.7 时标记需弹窗
  - 缓存：用户手动选列结果存 `app_meta` 表
- 必需锚定列缺失 → 返回错误信息（含具体缺失列名）

**验收要点**：
- 锚定列严格匹配（HR-18），不做模糊
- 数据指纹能区分 amount/date/card_no/account_no/serial_no
- 缺必需列时返回结构化错误
- 辅助列缺失不报错，记 WARNING

**依赖**：2.1

---

## 步骤 2.3 特征工程

**范围**：
- 实现 `feature/cell_type_probe.py`：单元格类型推断（FR-FEAT-01/02/03）
  - 类型：amount / date / card_no / account_no / serial_no / name_person / name_org / freetext / sequence / empty
- 实现 `feature/freetext_builder.py`：freetext 池化（FR-FEAT-04）
- 实现 `feature/entity_extractor.py`：pyahocorasick 扫 freetext_concat（FR-FEAT-05）
  - 实体词典从 samples 表动态构建（FR-FEAT-12）；初始无样本时词典为空
- 实现 `feature/counterparty_hash.py`：对方账号/卡号/名称合成哈希（FR-FEAT-06）
- 实现 `feature/amount_bucket.py`：金额桶化 + 对数变换（FR-FEAT-07/08/09）
- 实现 `feature/feature_row.py`：单行特征汇总数据类

**验收要点**：
- 10 种单元格类型能正确分类
- freetext_concat 拼接正确（跳过 sequence/empty）
- 实体抽取在无样本时返回空列表不报错
- 金额桶 5 档边界正确
- net_amount_log 公式：sign * log1p(abs(net_amount))

**依赖**：2.2, 1.3（读 samples 表构建词典）

---

## 步骤 2.4 户类识别与周期分析

**范围**：
- 实现 `feature/subject_kind_detector.py`：
  - 本方姓名来源优先级：(a) 姓名列 (b) 文件名开头（FR-KIND-02）
  - 个人户：2-4 字中文（FR-KIND-03）
  - 对公户：含"公司/有限/股份/集团/厂/中心/局/所/行/社/会/处/院"等（FR-KIND-04）
  - 户类标在流水级别（FR-KIND-05）
- 实现 `feature/periodic_analyzer.py`：
  - SQLite 窗口函数算 same_pair_count_90d / amount_cv_90d / interval_days_median / day_of_month_mode / is_periodic（FR-FEAT-10）
  - 写入 periodic_cache 表
- 实现 `dedup/dedup_key_builder.py`：
  - 8 字段 canonical 规范化（§6.8.1）
  - sha256 hash（JSON 数组格式）
  - 空值统一为 `<EMPTY>`

**验收要点**：
- "张三" → personal；"XX有限公司" → corporate
- 文件名 "张三_工商银行.xlsx" 能提取 "张三"
- 周期分析：28-33天间隔的重复对手方标记 is_periodic=1
- 去重键对相同数据（不同格式）生成相同 hash
- 收入 "1,234.56" 和 "1234.56" canonical 后一致

**依赖**：2.2, 2.3, 1.3

---
