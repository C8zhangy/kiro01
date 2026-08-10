@echo off
chcp 65001 >nul
echo === 镜合 打包脚本 ===
echo.

:: 检查 pyinstaller 是否可用
where pyinstaller >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 pyinstaller，请先安装：pip install pyinstaller
    exit /b 1
)

:: 检查 spec 文件是否存在
if not exist "镜合.spec" (
    echo [错误] 未找到 镜合.spec，请在项目根目录运行此脚本
    exit /b 1
)

echo [1/3] 清理旧构建...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
echo     清理完成

echo.
echo [2/3] 开始打包...
pyinstaller 镜合.spec --noconfirm --clean
if errorlevel 1 (
    echo.
    echo [错误] 打包失败，请查看上方日志
    exit /b 1
)

echo.
echo [3/3] 打包完成！
echo.
if exist "dist\镜合.exe" (
    for %%F in ("dist\镜合.exe") do (
        echo 输出文件：%%~fF
        echo 文件大小：%%~zF 字节
    )
) else (
    echo [警告] 未找到 dist\镜合.exe，请检查打包日志
)

echo.
echo 完成时间：%date% %time%
