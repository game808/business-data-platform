@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11 64-bit from python.org, then run this file again.
  pause
  exit /b 1
)
if not exist .packenv-win\Scripts\python.exe (
  py -3.11 -m venv .packenv-win
  if errorlevel 1 goto :failed
)
.packenv-win\Scripts\python.exe -m pip install -r requirements-desktop.txt
if errorlevel 1 goto :failed
.packenv-win\Scripts\python.exe -m PyInstaller DataPlatform.spec --noconfirm --distpath dist\windows-x64 --workpath build\windows-x64
if errorlevel 1 goto :failed
echo Build complete: dist\windows-x64\DataPlatform\DataPlatform.exe
echo Copy the entire DataPlatform folder. Do not copy the exe alone.
pause
exit /b 0
:failed
echo Build failed. Keep this window open and check the error above.
pause
exit /b 1
