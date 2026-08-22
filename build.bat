@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   building 电脑动作录制播放器 ...
echo ============================================

rem 若宏程序正在运行，exe 被占用会导致覆盖失败，先关闭它
taskkill /IM 电脑动作录制播放器.exe /F >nul 2>&1 && echo 已关闭正在运行的电脑动作录制播放器.exe
rem 上一轮的 exe 可能处于锁定状态，稍等片刻再开始打包
timeout /t 1 /nobreak >nul

pyinstaller --noconfirm --clean MacroRecorder.spec

if errorlevel 1 (
  echo.
  echo  BUILD FAILED
  pause
  exit /b 1
)

echo.
echo  DONE. Output: dist\电脑动作录制播放器.exe
echo  size:
dir /-c dist\电脑动作录制播放器.exe
echo.
pause
