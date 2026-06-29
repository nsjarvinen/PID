@echo off
set "D=%~dp0"
cd /d "%D%"

echo.
echo ============================================================
echo  FEA Cable Rating Software - Setup
echo ============================================================
echo.

echo [1/5] Checking Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo  ERROR: Python not found.
    echo  Download from https://www.python.org/downloads/
    echo  Tick "Add Python to PATH" then reinstall.
    echo.
    echo  Press any key to exit.
    pause >nul
    exit /b 1
)
python --version
echo.

echo [2/5] Checking virtual environment...
if exist "%D%venv\Scripts\activate.bat" (
    echo  Already exists.
) else (
    echo  Creating...
    python -m venv "%D%venv"
    echo  Done.
)
echo.

echo [3/5] Activating and checking packages...
call "%D%venv\Scripts\activate.bat"
python -c "import skfem" >nul 2>&1
if errorlevel 1 (
    echo  Installing packages ^(1-2 minutes^)...
    pip install scikit-fem numpy scipy matplotlib reportlab pillow
) else (
    echo  All packages present.
)
echo.

echo [4/5] Creating Data folder for input/output files...
if not exist "%D%Data\" (
    mkdir "%D%Data"
    echo  Created: %D%Data
) else (
    echo  Already exists: %D%Data
)
echo.

echo [5/5] Checking core files...
if exist "%D%cable_rating_fea.py"  (echo  cable_rating_fea.py   found) else (echo  MISSING: cable_rating_fea.py)
if exist "%D%run_with_report.py"   (echo  run_with_report.py    found) else (echo  MISSING: run_with_report.py)
if exist "%D%report_generator.py"  (echo  report_generator.py   found) else (echo  MISSING: report_generator.py)
if exist "%D%layout_image.py"      (echo  layout_image.py       found) else (echo  MISSING: layout_image.py)
if exist "%D%data_entry_gui.py"    (echo  data_entry_gui.py     found) else (echo  MISSING: data_entry_gui.py)
echo.

echo ============================================================
echo  Setup complete.
echo.
echo  Data folder (input/output files):
echo    %D%Data\
echo.
echo  To open the data entry form:
echo    python run_with_report.py
echo.
echo  To run an existing data file directly:
echo    python run_with_report.py Data\my_data_file.py
echo.
echo  To run the included example:
echo    python 132kV_3cables_1_0m_300mm_SB.py
echo ============================================================
echo.

echo @echo off > "%D%_activate_helper.bat"
echo cd /d "%D%" >> "%D%_activate_helper.bat"
echo call "%D%venv\Scripts\activate.bat" >> "%D%_activate_helper.bat"
echo echo Venv active. Ready. >> "%D%_activate_helper.bat"
echo echo. >> "%D%_activate_helper.bat"

start "FEA Cable Rating" cmd /k "%D%_activate_helper.bat"
