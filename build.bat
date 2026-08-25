@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   Building Macro Recorder ...
echo ============================================

rem Close previous packaged exe if still running (avoids file-lock on overwrite).
rem Do NOT put Chinese characters on taskkill lines: CMD+UTF-8 can break parsing
rem and abort the script BEFORE PyInstaller runs (no .exe produced).
if exist dist\*.exe (
  for %%F in (dist\*.exe) do taskkill /F /IM "%%~nxF" >nul 2>&1
)
ping -n 2 127.0.0.1 >nul

python -m PyInstaller --noconfirm --clean MacroRecorder.spec
if errorlevel 1 (
  echo.
  echo  BUILD FAILED
  echo  Tip: pip install pyinstaller
  pause
  exit /b 1
)

echo.
echo  DONE. Output folder: dist\
dir /b dist\*.exe
echo.
pause
