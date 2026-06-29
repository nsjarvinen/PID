FEA Cable Rating Software - Cable_FEA_clean Package
=================================================

This package is intended to be used as a NEW installation.
Do not copy it over the top of the old working folder.

Recommended installation steps
------------------------------
1. Close any running copies of the old software.
2. Rename or move the old folder, for example:
   Cable_FEA_old_2026_06_25
3. Unzip this package so the folder name is exactly:
   Cable_FEA_clean

   Example final path:
   C:\Users\nsjar\Downloads\Cable_FEA_clean
4. Double-click:
   setup_and_launch_clean_install.bat

What this package does
----------------------
- Creates a local Python virtual environment named venv.
- Installs required packages from requirements.txt.
- Verifies numpy, scipy, scikit-fem, matplotlib, reportlab, and pillow.
- Runs a basic Python syntax check.
- Launches run_with_report.py.
- Saves reports, plots, and data under the Data folder.

Important rule for future upgrades
----------------------------------
Treat every upgrade as a clean package unless there is a controlled migration step.
The working install folder for this version is named Cable_FEA_clean.
Old folders should be archived, not overwritten.

Files included
--------------
- cable_rating_fea.py
- run_with_report.py
- report_generator.py
- layout_image.py
- data_entry_gui.py
- 132kV_3cables_1_0m_300mm_SB.py
- requirements.txt
- version.py
- setup_and_launch_clean_install.bat
- _activate_helper_clean.bat
