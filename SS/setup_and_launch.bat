@echo off
set "D=%~dp0"
cd /d "%D%"

echo.
echo ============================================================
echo  FEA Cable Rating Software - Setup
echo ============================================================
echo.

echo [1/4] Checking Python...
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

echo [2/4] Checking virtual environment...
if exist "%D%venv\Scripts\activate.bat" (
    echo  Already exists.
) else (
    echo  Creating...
    python -m venv "%D%venv"
    echo  Done.
)
echo.

echo [3/4] Activating and checking packages...
call "%D%venv\Scripts\activate.bat"
python -c "import skfem" >nul 2>&1
if errorlevel 1 (
    echo  Installing packages (1-2 minutes)...
    pip install scikit-fem numpy scipy matplotlib reportlab
) else (
    echo  All packages present.
)
echo.

echo [4/4] Checking files...
if exist "%D%cable_rating_fea.py"  (echo  cable_rating_fea.py   found) else (echo  MISSING: cable_rating_fea.py)
if exist "%D%run_with_report.py"   (echo  run_with_report.py    found) else (echo  MISSING: run_with_report.py)
if exist "%D%report_generator.py"  (echo  report_generator.py   found) else (echo  MISSING: report_generator.py)
if exist "%D%data_entry_gui.py"    (echo  data_entry_gui.py     found) else (echo  MISSING: data_entry_gui.py)
echo.

echo ============================================================
echo  Setup complete.  This window is ready to use.
echo.
echo  To open the data entry form:
echo    python run_with_report.py
echo.
echo  To load an existing data file:
echo    python run_with_report.py my_data_file.py
echo ============================================================
echo.

:: Write a small helper that just activates the venv.
:: Then run cmd /k on that helper so cmd.exe owns the window.
echo @echo off > "%D%_activate_helper.bat"
echo cd /d "%D%" >> "%D%_activate_helper.bat"
echo call "%D%venv\Scripts\activate.bat" >> "%D%_activate_helper.bat"
echo echo Venv active. Ready. >> "%D%_activate_helper.bat"
echo echo. >> "%D%_activate_helper.bat"

start "FEA Cable Rating" cmd /k "%D%_activate_helper.bat"
