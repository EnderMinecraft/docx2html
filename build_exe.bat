@echo off
setlocal
echo Installing dependencies...
python -m pip install -r requirements.txt

echo Building standalone Windows executable...
python -m PyInstaller ^
  --noconfirm ^
  --windowed ^
  --name "DocxToHtml" ^
  --collect-all PySide6 ^
  --hidden-import lxml.etree ^
  main.py

echo.
echo Build complete! Executable is in dist\DocxToHtml\DocxToHtml.exe
pause
