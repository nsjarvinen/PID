@echo off
setlocal
set "D=%~dp0"
if not exist "%D%venv\Scripts\activate.bat" (
    echo No virtual environment found in: %D%venv
    echo Run setup_and_launch_clean_install.bat first.
    pause
    exit /b 1
)
call "%D%venv\Scripts\activate.bat"
cd /d "%D%"
echo Activated Cable_FEA_clean FEA Cable Rating environment.
echo Folder: %D%
cmd /k
