@echo off
chcp 65001 >nul
setlocal

:: ============================================================
:: 监小盒 - 一键打包脚本
:: 用法：双击 build.bat 或在终端运行
:: 输出：dist\监小盒.exe
:: ============================================================

set "PROJECT_ROOT=%~dp0"
set "VENV=%PROJECT_ROOT%.venv"
set "PYTHON=%VENV%\Scripts\python.exe"
set "PIP=%VENV%\Scripts\pip.exe"
set "SPEC=%PROJECT_ROOT%build\monitor_box.spec"
set "DIST=%PROJECT_ROOT%dist"

echo.
echo ========================================
echo   监小盒 自动打包
echo   %date% %time%
echo ========================================
echo.

:: 1. 检查虚拟环境
if not exist "%PYTHON%" (
    echo [错误] 未找到虚拟环境: %VENV%
    echo        请先运行: python -m venv .venv
    goto :error
)

:: 2. 激活虚拟环境并检查 PyInstaller
echo [1/5] 检查 PyInstaller...
"%PYTHON%" -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo       PyInstaller 未安装，正在安装...
    "%PIP%" install pyinstaller -q
    if errorlevel 1 (
        echo [错误] PyInstaller 安装失败
        goto :error
    )
)
echo       OK

:: 3. 安装项目依赖
echo [2/5] 检查项目依赖...
"%PIP%" install -r "%PROJECT_ROOT%requirements.txt" -q 2>nul
if not exist "%PROJECT_ROOT%requirements.txt" (
    "%PIP%" install -e "%PROJECT_ROOT%" -q 2>nul
)
echo       OK

:: 4. 运行安全检查（可选，失败不阻塞）
echo [3/5] 运行预打包检查...
"%PYTHON%" "%PROJECT_ROOT%scripts\scan_bare_print.py" 2>nul
if errorlevel 1 (
    echo       [警告] 发现裸 print 语句，建议清理
) else (
    echo       OK
)

:: 5. 清理旧产物
echo [4/5] 清理旧产物...
if exist "%DIST%\监小盒.exe" del /q "%DIST%\监小盒.exe"
echo       OK

:: 6. 执行打包
echo [5/5] PyInstaller 打包中...
echo.
"%PYTHON%" -m PyInstaller "%SPEC%" --distpath "%DIST%" --workpath "%PROJECT_ROOT%build\temp" --clean --noconfirm
if errorlevel 1 (
    echo.
    echo [错误] 打包失败！请查看上方错误信息。
    goto :error
)

:: 7. 验证产物
echo.
if exist "%DIST%\监小盒.exe" (
    for %%A in ("%DIST%\监小盒.exe") do set "FILESIZE=%%~zA"
    echo ========================================
    echo   打包成功！
    echo   输出: %DIST%\监小盒.exe
    call set "SIZEMB=%%FILESIZE:~0,-6%%"
    echo   大小: 约 %FILESIZE% bytes
    echo ========================================
) else (
    echo [错误] 打包产物未找到
    goto :error
)

:: 8. 运行打包后验证（可选）
if exist "%PROJECT_ROOT%scripts\post_build_verify.py" (
    echo.
    echo [后验证] 运行 post_build_verify...
    "%PYTHON%" "%PROJECT_ROOT%scripts\post_build_verify.py"
)

echo.
echo 完成！
goto :end

:error
echo.
echo ========================================
echo   打包失败，请检查错误信息
echo ========================================
pause
exit /b 1

:end
pause
exit /b 0
