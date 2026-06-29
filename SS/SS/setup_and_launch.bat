@echo off

:: Get the folder this .bat file lives in
set "D=%~dp0"

:: Run cmd.exe as the top-level process with all setup commands inline.
:: /k means "run these commands then stay open".
:: This way cmd.exe is the parent - nothing can close it.

cmd.exe /k "cd /d "%D%" && echo. && echo ============================================================ && echo  FEA Cable Rating Software - Setup && echo ============================================================ && echo. && echo Checking Python... && python --version || (echo ERROR: Python not found. Download from python.org && goto :eof) && echo. && echo Checking virtual environment... && (if exist "%D%venv\Scripts\activate.bat" (echo Already exists.) else (python -m venv "%D%venv" && echo Created.)) && echo. && echo Activating... && call "%D%venv\Scripts\activate.bat" && echo. && echo Checking packages... && (python -c "import skfem" 2>nul && echo Already installed.) || (echo Installing packages... && pip install scikit-fem numpy scipy matplotlib) && echo. && echo ============================================================ && echo  Ready. Type your command below. && echo. && echo  python run_case_study_1.py && echo  python run_5cables.py && echo ============================================================ && echo."
