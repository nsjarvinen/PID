@echo off
setlocal EnableExtensions EnableDelayedExpansion

rem ============================================================
rem  FEA Cable Rating Software - Cable_FEA_clean Setup and Launch
rem
rem  Use this BAT only inside a NEW clean installation folder.
rem  Old project folders should be moved/renamed before using this.
rem  This script does not repair or depend on old files.
rem ============================================================

set "D=%~dp0"
cd /d "%D%" || (
    echo ERROR: Cannot change to script folder: %D%
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  FEA Cable Rating Software - Cable_FEA_clean Setup and Launch
echo ============================================================
echo Install folder: %D%
for %%I in ("%D%.") do set "FOLDERNAME=%%~nxI"
if /I not "!FOLDERNAME!"=="Cable_FEA_clean" (
    echo.
    echo WARNING: This package is intended to run from a folder named Cable_FEA_clean.
    echo Current folder name: !FOLDERNAME!
    echo It can still run, but future instructions assume Cable_FEA_clean.
    echo.
)
echo.

rem --- Required clean project files ---
set "MISSING=0"
call :CHECKFILE "cable_rating_fea.py"
call :CHECKFILE "run_with_report.py"
call :CHECKFILE "report_generator.py"
call :CHECKFILE "layout_image.py"
call :CHECKFILE "data_entry_gui.py"
call :CHECKFILE "requirements.txt"
if "%MISSING%"=="1" goto :FILESFAIL

rem --- Warn if downloaded duplicate-name files are present ---
set "DUPES=0"
for %%F in ("cable_rating_fea(1).py" "run_with_report(1).py" "report_generator(1).py" "layout_image(1).py" "data_entry_gui(1).py") do (
    if exist "%D%%%~F" set "DUPES=1"
)
if "%DUPES%"=="1" (
    echo.
    echo WARNING: Files with ^(1^) duplicate suffixes were found.
    echo This clean installer will ignore them. Remove them if they are old copies.
    echo.
)

rem --- Find Python. Prefer Python launcher, then python on PATH. ---
set "PY="
py -3.12 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3.12"
if not defined PY (
    py -3 --version >nul 2>&1
    if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
    python --version >nul 2>&1
    if not errorlevel 1 set "PY=python"
)

if not defined PY (
    echo ERROR: Python was not found.
    echo Install Python 3.12 from python.org and tick "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

echo [1/6] Python found:
%PY% --version
if errorlevel 1 goto :PYFAIL
echo.

echo [2/6] Creating/checking clean virtual environment...
if not exist "%D%venv\Scripts\python.exe" (
    %PY% -m venv "%D%venv"
    if errorlevel 1 goto :VENVFAIL
    echo   Created: %D%venv
) else (
    echo   Existing venv found in this NEW install folder.
    echo   It will be updated using requirements.txt.
)
echo.

set "VPY=%D%venv\Scripts\python.exe"

echo [3/6] Upgrading installer tools...
"%VPY%" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :PIPFAIL
echo.

echo [4/6] Installing/upgrading required packages from requirements.txt...
"%VPY%" -m pip install --upgrade -r "%D%requirements.txt"
if errorlevel 1 goto :PKGFAIL
echo.

echo [5/6] Verifying imports...
"%VPY%" -c "import numpy, scipy, skfem, matplotlib, reportlab, PIL; print('All required packages import correctly.')"
if errorlevel 1 goto :VERIFYFAIL
echo.

echo [6/6] Checking project syntax...
if not exist "%D%Data\" mkdir "%D%Data"
"%VPY%" -m py_compile cable_rating_fea.py run_with_report.py report_generator.py layout_image.py data_entry_gui.py
if errorlevel 1 goto :COMPILEFAIL
echo.

echo ============================================================
echo  Clean install setup complete.
echo  Launching GUI now.
echo  Outputs will be saved under: %D%Data
echo ============================================================
echo.

"%VPY%" "%D%run_with_report.py"
set "RC=%ERRORLEVEL%"
echo.
echo Program exited with code %RC%.
echo Press any key to close this window.
pause >nul
exit /b %RC%

:CHECKFILE
if exist "%D%%~1" (
    echo   %~1 found
) else (
    echo   MISSING: %~1
    set "MISSING=1"
)
exit /b 0

:PYFAIL
echo ERROR: Python check failed.
goto :FAIL
:VENVFAIL
echo ERROR: Could not create virtual environment.
goto :FAIL
:PIPFAIL
echo ERROR: Could not upgrade pip/setuptools/wheel.
goto :FAIL
:PKGFAIL
echo ERROR: Package installation failed.
goto :FAIL
:VERIFYFAIL
echo ERROR: One or more required packages still cannot be imported.
goto :FAIL
:FILESFAIL
echo ERROR: One or more required clean project files are missing.
goto :FAIL
:COMPILEFAIL
echo ERROR: Python syntax check failed. See messages above.
goto :FAIL
:FAIL
echo.
echo Clean install setup did not complete. Review the messages above.
echo Press any key to close this window.
pause >nul
exit /b 1
