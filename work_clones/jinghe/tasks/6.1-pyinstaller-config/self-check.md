# 自检报告：6.1 PyInstaller 配置与图标资源

> 执行者：执行者-Sonnet 4.6
> 完成时间：2026-05-20 07:57:26
> 任务卡版本：6.1-v1
> 测试状态：PASSED

## 1. 文件变更清单

- 镜合.spec（新增：PyInstaller onefile 配置，含 datas/hiddenimports/excludes/EXE）
- version_info.txt（新增：VSVersionInfo 结构，ProductName=镜合，FileVersion=1.0.0.0）
- build_exe.bat（新增：一键打包脚本，含 pyinstaller 可用性检查和 errorlevel 处理）
- src/utils/paths.py（修改：新增 get_resource_path 函数，import sys）
- assets/icons/app.ico（新增：复制 idle.ico 作为占位，待后续替换为正式图标）

## 2. 偏离声明

- app.ico 使用 idle.ico 复制作为占位，task-card 已说明"若缺 app.ico 在任务中创建占位"，符合要求。

## 3. 已知问题

无（实际打包在步骤 6.2 执行）
