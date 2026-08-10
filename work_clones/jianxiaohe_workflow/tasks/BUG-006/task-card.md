# BUG修复卡：BUG-006 EXE打包后日志写入临时目录，退出即丢失

## 1 问题描述
- 现象：EXE 打包后运行，exe 同级目录看不到 data/00 运行日志/，日志被写到 PyInstaller 临时解压目录，程序退出后随临时目录清理
- 复现：打包exe→双击运行→操作后退出→exe同级无 data/ 目录
- 优先级：高

## 2 根因定位
- 可疑文件：src/bootstrap/config_loader.py
- 可疑函数：`_resolve_config_dir`
- 推测原因：`Path(__file__).resolve().parents[2]` 在 frozen 模式下解析到 `sys._MEIPASS` 临时目录，导致 data_dir 拼接到临时目录下

## 3 修复方案
- 改什么：`src/bootstrap/config_loader.py` 的 `_resolve_config_dir` 函数
- 怎么改：frozen 模式下用 `Path(sys.executable).parent` 作为根目录，文件顶部确保 `import sys`：
  ```python
  def _resolve_config_dir(config_dir: Path | None) -> Path:
      if config_dir is None:
          if getattr(sys, "frozen", False):
              return Path(sys.executable).parent
          return Path(__file__).resolve().parents[2]
      return Path(config_dir).expanduser().resolve()
  ```

## 4 验收标准
- [ ] 打包exe后运行，exe同级目录出现 data/00 运行日志/ 及日志文件
- [ ] 开发模式（python直接运行）行为不变
- [ ] 现有测试全绿

## 5 约束
- 只改 config_loader.py
- 不重构不扩展
- 不改接口签名
