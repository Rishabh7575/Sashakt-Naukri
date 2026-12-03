@echo off
echo Installing requirements...
pip install openpyxl pyinstaller

echo.
echo Building HR Auto-Sender...
python -m PyInstaller --noconfirm --onefile --windowed ^
    --paths app ^
    --name "HR_AutoSender" ^
    --exclude-module matplotlib ^
    --exclude-module scipy ^
    --exclude-module PyQt5 ^
    --exclude-module PyQt6 ^
    --exclude-module PySide2 ^
    --exclude-module PySide6 ^
    --exclude-module IPython ^
    --exclude-module jupyter ^
    --exclude-module notebook ^
    --exclude-module PIL ^
    --add-data "app;app" ^
    --add-data "data;data" ^
    --add-data "resume;resume" ^
    --add-data "templates;templates" ^
    --add-data ".env.example;." ^
    "run_gui.py"

echo.
echo Build complete! You can find the application in the "dist" folder.
echo You can run "dist\HR_AutoSender.exe" directly.
pause
