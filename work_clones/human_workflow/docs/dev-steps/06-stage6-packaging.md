# 阶段六：打包分发

> 3 个步骤，目标：把整个项目打包为单个 `镜合.exe`，双击直接运行，无需安装、无需 Python 环境。

---

## 步骤 6.1 — PyInstaller 配置与图标资源

### ① 目标
准备 PyInstaller 的 spec 配置文件和必要的资源文件（图标、动画帧）。

### ② 前置依赖
全阶段一~五完成。

### ③ 产出物

- `镜合.spec` — PyInstaller 配置
- `assets/icons/app.ico` — 主程序图标（多尺寸 16/32/48/256）
- `assets/icons/idle.ico`、`syncing.ico`、`paused.ico`、`error.ico` — 托盘状态图标
- `assets/anim/*/frame_*.png` — 动效悬浮窗的帧动画
- `build_exe.bat` — 一键打包脚本

### ④ 实现要点

**镜合.spec**：
```python
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

a = Analysis(
    ['src/main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('assets', 'assets'),  # 整个 assets 目录嵌入
    ],
    hiddenimports=[
        'win32timezone',          # pywin32 自启需要
        'win32gui', 'win32con', 'win32api', 'win32file',
        'PIL._tkinter_finder',    # PIL 与 tkinter 集成
        'tomli_w',                # TOML 写入
    ] + collect_submodules('watchdog'),
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        'matplotlib', 'numpy', 'scipy', 'pandas',
        'IPython', 'jupyter', 'notebook',
        'PyQt5', 'PyQt6', 'PySide6',
        'test', 'unittest',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='镜合',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,                    # UPX 压缩（需先安装）
    upx_exclude=[
        'vcruntime140.dll',      # UPX 压缩这些 DLL 会报错
        'python3*.dll',
    ],
    runtime_tmpdir=None,
    console=False,               # 无控制台窗口
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icons/app.ico',
    onefile=True,                # 单文件
    version='version_info.txt',  # 版本信息
)
```

**version_info.txt**（exe 属性页显示用）：
```
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', '镜合'),
        StringStruct('FileDescription', '镜合 - 文件夹双向同步工具'),
        StringStruct('FileVersion', '1.0.0.0'),
        StringStruct('InternalName', 'jinghe'),
        StringStruct('OriginalFilename', '镜合.exe'),
        StringStruct('ProductName', '镜合'),
        StringStruct('ProductVersion', '1.0.0.0'),
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [0x0409, 1200])])
  ]
)
```

**资源访问**（适配打包后路径）：
```python
# src/utils/paths.py 增加
def get_resource_path(relative: str) -> Path:
    """获取打包后的资源文件路径"""
    if getattr(sys, 'frozen', False):
        # PyInstaller --onefile 解压到临时目录
        base = Path(sys._MEIPASS)
    else:
        # 开发模式：项目根目录
        base = Path(__file__).resolve().parents[2]
    return base / relative

# 使用：
icon_path = get_resource_path("assets/icons/idle.ico")
```

**build_exe.bat**：
```batch
@echo off
chcp 65001
echo === 清理旧构建 ===
rmdir /s /q build
rmdir /s /q dist

echo === 开始打包 ===
pyinstaller 镜合.spec --noconfirm --clean

echo === 完成 ===
dir dist\镜合.exe
echo.
echo 输出：dist\镜合.exe
```

### ⑤ 验收标准
- [ ] `assets/` 目录包含全部图标和动画帧
- [ ] 图标 `app.ico` 多尺寸合一（用 `magick` 或 `pillow` 制作）
- [ ] `镜合.spec` 文件存在且语法正确
- [ ] `build_exe.bat` 能一键执行打包流程
- [ ] PyInstaller 不报"hidden import"警告

### ⑥ 验证方法

```cmd
build_exe.bat
```

打包过程无 ERROR 即可。

### ⑦ 风险与注意
- pywin32 的 hidden import 容易遗漏，缺一个就启动崩溃，建议从 `import` 语句反查
- UPX 压缩能减小 30~40% 体积但增加启动时间（~1 秒），仅生产打包启用，调试时关闭
- icon 路径必须是绝对路径或相对 spec 文件的路径
- `--onefile` 模式启动时会解压到 `%TEMP%`，每次启动慢 1~3 秒，但用户体验上"双击直接运行"更重要
- assets 嵌入后访问必须用 `sys._MEIPASS`，所有读资源的代码统一走 `get_resource_path`

---

## 步骤 6.2 — 单文件 exe 打包与瘦身

### ① 目标
打包出最终的 `镜合.exe`，体积控制在 20MB 以内。

### ② 前置依赖
6.1。

### ③ 产出物

`dist/镜合.exe`

### ④ 实现要点

**瘦身策略**：

1. **excludes 排除大依赖**：matplotlib、numpy、test 等（spec 已配置）

2. **UPX 压缩**：从 https://upx.github.io/ 下载，放到 PATH 或指定 `upx_dir` 参数

3. **冗余 DLL 清理**：检查 `dist/` 中是否有多个 Python DLL 副本（`python311.dll` 不应重复）

4. **清理 site-packages**：打包时只引入实际用到的子模块
   ```python
   # 错误：会引入整个 PIL
   from PIL import ImageTk
   
   # 正确：用 collect_submodules 显式控制
   ```

5. **检查实际打包内容**：
   ```cmd
   pyinstaller 镜合.spec --noconfirm --clean --debug all
   ```
   查看 `build/镜合/warn-镜合.txt` 找到不必要的依赖

**预期体积**：

| 阶段 | 体积 |
|------|------|
| 无任何排除 | 60~80 MB |
| 加 excludes | 30~40 MB |
| UPX 压缩后 | 15~20 MB |

**启动性能**：

- 首次启动：3~5 秒（解压到 TEMP）
- 后续启动：1~2 秒（TEMP 缓存）

### ⑤ 验收标准
- [ ] `dist/镜合.exe` 文件存在
- [ ] 文件大小 ≤ 25 MB（理想 ≤ 20 MB）
- [ ] 双击 exe 能正常启动
- [ ] 程序图标正确显示（任务栏、文件管理器、托盘）
- [ ] exe 文件属性中能看到正确的版本信息（"镜合"、"1.0.0.0"）
- [ ] 启动后所有功能正常（托盘、菜单、双击悬浮窗、同步）
- [ ] 不需要任何额外的文件（DLL、配置）

### ⑥ 验证方法

```cmd
:: 1. 打包
build_exe.bat

:: 2. 查看体积
dir dist\镜合.exe

:: 3. 双击运行验证
explorer dist
```

### ⑦ 风险与注意
- UPX 压缩的 exe 会被某些杀毒软件误报为恶意软件，给用户使用建议（添加白名单或考虑取消 UPX）
- 杀软误报频率：UPX 后 ~30% 误报，无 UPX ~5% 误报。**最终决策**：体积优先，启用 UPX，文档中说明
- 打包后 DPI 缩放问题：高分屏上 GUI 可能模糊，需要在 main 早期调用 `ctypes.windll.shcore.SetProcessDpiAwareness(2)`
- 路径中含中文（`%APPDATA%\镜合`）在 PyInstaller 解压临时目录时正常，无需特殊处理

---

## 步骤 6.3 — 干净环境验证

### ① 目标
在没有 Python 环境的电脑上验证 exe 能正常运行。

### ② 前置依赖
6.2。

### ③ 产出物

`docs/dev-steps/release-checklist.md` — 发布前测试清单

### ④ 实现要点

**验证方式**：
1. 准备一台干净的 Windows 10/11 电脑（或虚拟机），无 Python、无开发工具
2. 拷贝 `镜合.exe` 到该电脑
3. 双击运行
4. 按发布清单逐项验证

**发布清单**：

```markdown
## 干净环境验证清单

### 启动
- [ ] 双击 exe 能正常启动
- [ ] 5 秒内托盘图标出现
- [ ] 启动期间无报错弹窗
- [ ] %APPDATA%\镜合\ 目录被自动创建
- [ ] config\app.toml 自动生成（默认配置）
- [ ] logs\app.log 有启动记录

### 基本功能
- [ ] 右键托盘菜单完整显示
- [ ] 双击托盘弹出动效悬浮窗
- [ ] 通过菜单添加文件夹对成功
- [ ] 首次同步策略弹窗弹出并能完成
- [ ] A 端创建文件 5 秒内同步到 B 端
- [ ] A 端删除文件后 B 端跟随删除
- [ ] 修改文件能同步

### 系统集成
- [ ] 开机自启勾选后写入注册表
- [ ] 重启系统后程序自动启动
- [ ] 菜单"打开日志目录"打开文件管理器
- [ ] 菜单"打开配置文件"打开默认编辑器

### 异常场景
- [ ] 拔出移动硬盘出现通知
- [ ] 插回后自动恢复同步
- [ ] 文件被占用时不影响其他文件同步
- [ ] kill 进程后重启能续传

### 卸载
- [ ] 删除 exe 不影响系统其他功能
- [ ] 用户手动删除 %APPDATA%\镜合\ 即完整清理
- [ ] 注册表中开机自启项可手动删除（提供文档说明）

### DPI/缩放
- [ ] 100% 缩放下界面正常
- [ ] 125%、150% 缩放下界面不模糊不错位
- [ ] 多显示器场景悬浮窗位置正确
```

### ⑤ 验收标准
- [ ] 发布清单所有项通过
- [ ] 测试报告记录测试机型、Win 版本、测试日期
- [ ] 已知问题列表（如杀软误报需用户加白名单）
- [ ] README 或快速使用说明已更新

### ⑥ 验证方法

按清单手动执行，结果填入 `docs/test-reports/release-v1.0.md`。

### ⑦ 风险与注意
- 干净环境必须真的干净（虚拟机最好），开发机上残留的 Python/DLL 可能掩盖问题
- Win10 和 Win11 的托盘行为略有不同（Win11 默认折叠隐藏），都要测
- 杀毒软件（特别是 360、火绒、Defender）的拦截行为各不相同，至少测试 3 种
- 中文系统和英文系统都要测一次

---

## 阶段六完成标志

- [ ] 3 个步骤全部通过验收
- [ ] 单文件 exe 体积 ≤ 25 MB
- [ ] 干净环境运行通过
- [ ] 发布清单签字确认
- [ ] **可以发布给真实用户使用**

---

## 项目最终交付物

```
发布包/
├── 镜合.exe                  # 主程序（单文件）
└── README.txt                # 使用说明（可选）
```

附带文档（仓库内）：
```
docs/
├── PROJECT.md                # 项目导航
├── implementation-plan.md    # 执行方案
├── technical-design.md       # 技术方案
├── code-map.md              # 代码地图
├── dev-steps/               # 开发步骤（本目录）
│   ├── 00-overview.md
│   ├── 01-stage1-infrastructure.md
│   ├── 02-stage2-core-engine.md
│   ├── 03-stage3-gui.md
│   ├── 04-stage4-system.md
│   ├── 05-stage5-robustness.md
│   └── 06-stage6-packaging.md
└── test-reports/            # 测试报告
```

---

## 后续可选工作

完成 v1.0 发布后，根据用户反馈考虑：

| 增强 | 优先级 | 说明 |
|------|-------|------|
| 增量备份/版本历史 | 中 | 保留近 N 个版本以便误删恢复 |
| 同步速度限制 | 中 | 用户可设定最大带宽占用 |
| 同步规则细化 | 低 | 仅同步特定大小、特定时间段 |
| 网络同步（SMB/FTP）| 低 | 跨主机同步 |
| 命令行接口 | 低 | 给脚本/自动化调用 |
| 多语言支持 | 低 | 英文界面 |
| 加密同步 | 低 | 同步前加密 |
