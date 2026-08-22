@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   building MacroRecorder ...
echo ============================================

rem 若宏程序正在运行，exe 被占用会导致覆盖失败，先关闭它
taskkill /IM MacroRecorder.exe /F >nul 2>&1 && echo 已关闭正在运行的 MacroRecorder.exe
rem 上一轮的 exe 可能处于锁定状态，稍等片刻再开始打包
timeout /t 1 /nobreak >nul

pyinstaller --noconfirm --clean --onefile --windowed --name MacroRecorder --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 --hidden-import pynput._util.win32 --collect-submodules pynput main.py

if errorlevel 1 (
  echo.
  echo  BUILD FAILED
  pause
  exit /b 1
)

echo.
echo  DONE. Output: dist\MacroRecorder.exe
echo  size:
dir /-c dist\MacroRecorder.exe | findstr MacroRecorder.exe
echo.
pause
