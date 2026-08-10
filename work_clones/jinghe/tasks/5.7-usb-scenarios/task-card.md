# 任务卡：5.7 移动硬盘场景测试

> 规划者：planner-window (Kiro / Opus 4.6)
> 创建时间：2026-05-20 07:29:46
> 任务卡版本：5.7-v1
> 对应开发步骤：docs/dev-steps/05-stage5-robustness.md 步骤 5.7

## 1. 任务范围

做：
- 新增 `tests/manual/usb_scenarios.md`（11 条手动测试清单，含执行步骤、预期结果、记录模板）
- 新增 `tests/manual/usb_test_helpers.py`（辅助脚本：生成测试数据、校验 A/B 一致性、清理 USB 端文件）

不做：
- 不实际执行测试（需要真实 USB 硬件，由用户后续完成）
- 不修改 src/ 代码（纯测试文档+辅助脚本）
- 不做自动化 USB 模拟（mock 拔插已在 4.3 单元测试覆盖）

## 2. 依赖检查

| 步骤 | 接口 |
|------|------|
| 4.3 | `DeviceMonitor` 已实现拔插检测 |
| 5.4 | `SyncManager.recover()` 启动恢复已实现 |
| 2.4 | `Syncer.copy_file()` 大文件支持 |

## 3. 接口契约

### 产出 1：`tests/manual/usb_scenarios.md`

文档结构：
```markdown
# USB 移动硬盘手动测试清单

## 测试前准备
- 硬件清单（USB2/3/SSD、不同文件系统）
- 测试数据准备步骤（用 helpers 脚本）
- 日志收集位置

## 测试用例 U1~U11
每个用例固定结构：
- 编号 + 标题
- 前置条件
- 执行步骤（编号列表）
- 预期结果（可勾选）
- 实际结果记录（待填）
- 通过 / 失败 / 跳过（待填）
- 备注（异常截图、日志摘录）

## 测试报告模板
最后汇总通过率、问题清单、待修复项。
```

### 产出 2：`tests/manual/usb_test_helpers.py`

```python
"""USB 手动测试辅助脚本（不是 pytest，由测试者直接 python 运行）。"""

def generate_test_data(target: Path, profile: str) -> None:
    """生成测试数据集。

    Args:
        target: 目标目录。
        profile: 'small' (1MB×100) | 'mixed' (含小/中/大) | 'large' (5GB 单文件)。
    """

def verify_consistency(a: Path, b: Path, ignore_patterns: list[str] | None = None) -> dict:
    """对比 A/B 两端文件一致性。

    Returns: {'identical': int, 'only_a': list, 'only_b': list, 'diff': list}
    """

def cleanup(path: Path) -> None:
    """清理测试目录（带二次确认）。"""
```

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 陷阱 |
|------|------|------|------|
| 测试形式 | Markdown 清单 + 辅助脚本 | 手动测试不能自动化 | 表格留空让测试者填 |
| 文件系统差异 | U6/U7/U8 分别覆盖 FAT32/exFAT/NTFS | dev-steps 已规定 | FAT32 单文件 4GB 上限要专测 |
| 数据生成 | 多 profile（small/mixed/large） | 不同场景测不同侧重 | mixed 用于综合验证 |
| 一致性校验 | 大小+mtime（容差 2s）+ 抽样哈希 | FAT32 mtime 精度 2s | 全文件哈希 5GB 太慢 |
| 清理脚本 | 二次确认 + dry-run 选项 | 防误删用户文件 | input() 阻塞，--yes 跳过 |
| 大文件生成 | 稀疏文件（FAT32 不支持→ 退化为真写） | FAT32 兼容 | 检测文件系统再决定 |

## 4.1 易错点详解

### G1：清理脚本必须有保护

```python
def cleanup(path: Path, force: bool = False) -> None:
    """清理目录前二次确认，防误删。"""
    path = path.resolve()
    # 安全检查：不能是根目录、用户主目录、Windows 系统目录
    forbidden = [Path("C:/"), Path.home(), Path("C:/Windows")]
    if path in [p.resolve() for p in forbidden]:
        raise ValueError(f"拒绝清理保护目录：{path}")
    if not force:
        confirm = input(f"将删除 {path} 下所有内容，确认？(yes/no): ")
        if confirm.lower() != "yes":
            print("已取消")
            return
    shutil.rmtree(path, ignore_errors=True)
```

关键点：
- 必须先 resolve() 避免相对路径绕过
- 保护目录黑名单
- 默认需用户输入 "yes" 才执行
- `--force` 或 `force=True` 给脚本化使用

### G4：路径处理 — 文件系统检测

```python
def detect_filesystem(path: Path) -> str:
    """返回路径所在分区的文件系统类型（NTFS / FAT32 / exFAT / 其他）。"""
    if sys.platform != "win32":
        return "unknown"
    import ctypes
    drive = path.resolve().drive + "\\"
    fs_buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.kernel32.GetVolumeInformationW(
        drive, None, 0, None, None, None, fs_buf, 256
    )
    return fs_buf.value
```

关键点：
- 用 GetVolumeInformationW 获取文件系统类型
- 决定是否能用稀疏文件（FAT32 不支持）
- 决定 mtime 容差（FAT32=2s，NTFS=0.001s）

### G5：一致性校验抽样哈希

```python
def verify_consistency(a: Path, b: Path) -> dict:
    """对比 A/B 文件一致性。大文件抽样哈希避免全读。"""
    result = {"identical": 0, "only_a": [], "only_b": [], "diff": []}
    a_files = {p.relative_to(a).as_posix(): p for p in a.rglob("*") if p.is_file()}
    b_files = {p.relative_to(b).as_posix(): p for p in b.rglob("*") if p.is_file()}
    for rel in a_files.keys() - b_files.keys():
        result["only_a"].append(rel)
    for rel in b_files.keys() - a_files.keys():
        result["only_b"].append(rel)
    for rel in a_files.keys() & b_files.keys():
        if _files_equal(a_files[rel], b_files[rel]):
            result["identical"] += 1
        else:
            result["diff"].append(rel)
    return result

def _files_equal(p1: Path, p2: Path, sample_kb: int = 64) -> bool:
    s1, s2 = p1.stat(), p2.stat()
    if s1.st_size != s2.st_size:
        return False
    if abs(s1.st_mtime - s2.st_mtime) > 2:  # FAT32 容差
        return False
    # 抽样：开头 + 中间 + 末尾各 64KB
    return _sample_hash(p1) == _sample_hash(p2)
```

关键点：
- `rglob("*")` 递归扫描
- 大小+mtime 不一致即判 diff（不需要哈希）
- 抽样哈希加速（5GB 文件不全读）

## 5. 验收标准

- [ ] `tests/manual/usb_scenarios.md` 存在
- [ ] 文档含测试前准备章节（硬件清单、数据准备）
- [ ] 文档含 11 条用例（U1~U11），每条结构完整
- [ ] 每条用例含：编号、标题、前置、步骤、预期、记录区
- [ ] 文档末尾含测试报告汇总模板
- [ ] `tests/manual/usb_test_helpers.py` 存在
- [ ] `generate_test_data` 支持 small/mixed/large 三种 profile
- [ ] `verify_consistency` 返回 dict 含 identical/only_a/only_b/diff
- [ ] `verify_consistency` 用大小+mtime+抽样哈希对比
- [ ] `cleanup` 含保护目录黑名单（拒绝 C:\、用户主目录等）
- [ ] `cleanup` 默认需 input("yes") 确认；`force=True` 跳过
- [ ] 含 `detect_filesystem` 函数返回 NTFS/FAT32/exFAT
- [ ] 文档时间戳格式 `YYYY-MM-DD HH:MM:SS`
- [ ] 无裸 print（helpers 用 logging 或允许 print 配合 main）
- [ ] 公共函数有类型注解 + docstring
- [ ] usb_test_helpers.py ≤ 300 行，函数 ≤ 50 行
- [ ] usb_scenarios.md 行数 ≤ 500（清单文档可较长）
- [ ] python tests/manual/usb_test_helpers.py --help 能输出帮助信息

## 6. 测试要点

- generate_test_data: profile=small → 100 个 1MB 文件
- generate_test_data: profile=mixed → 含小/中/大文件
- generate_test_data: profile=large → 5GB 单文件
- verify_consistency: A 多一个文件 → only_a 含该文件
- verify_consistency: B 多一个文件 → only_b 含该文件
- verify_consistency: 大小不同 → diff 含该文件
- verify_consistency: mtime 差 < 2s → 视为 identical
- cleanup: 默认调用 → 需要 input
- cleanup: force=True → 直接删除
- cleanup: 路径=用户主目录 → 抛 ValueError
- detect_filesystem: 返回非空字符串
- 文档校验：U1~U11 标号连续，无遗漏
