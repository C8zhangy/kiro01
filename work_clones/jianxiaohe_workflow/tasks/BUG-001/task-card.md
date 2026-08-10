# BUG修复卡：BUG-001 EXE双击静默崩溃无任何反应

## 1 问题描述
- 现象：EXE文件已生成，双击后无任何反应（无窗口、无报错、无进程），程序静默崩溃
- 复现步骤：双击 dist/ 下生成的 .exe 文件 → 无任何界面或提示出现
- 优先级：高

## 2 根因定位
- 可疑文件：`src/app_entry_main.py`、`src/bootstrap/mutex_guard.py`
- 可疑函数：`main()`（入口）、`ensure_single_instance()`
- 推测原因：入口无顶层异常捕获，import阶段或early init失败时异常被吞没（PyInstaller打包后路径/依赖缺失导致ImportError），用户无法感知错误

## 3 修复方案
- 改什么：`src/app_entry_main.py`
- 怎么改：
  1. 在 `if __name__ == "__main__"` 中用 `try/except Exception` 包裹 `main()` 调用
  2. except 分支用 `tkinter.messagebox.showerror` 弹窗显示完整traceback，确保用户可见
  3. 将 import 语句移入 `main()` 函数体内（延迟导入），使顶层 try/except 能捕获import失败

## 4 验收标准
- [ ] 按复现步骤操作不再静默崩溃，异常时弹窗显示错误信息
- [ ] 多开拦截正常工作（已运行时再次双击弹窗提示"监小盒程序已在运行"）
- [ ] 相关单元测试通过
- [ ] 无回归（现有测试全绿）

## 5 约束
- 只改 `src/app_entry_main.py`
- 不重构不扩展
- 不改接口签名
