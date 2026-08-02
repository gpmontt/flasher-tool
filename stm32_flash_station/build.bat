@echo off
REM Build the single-file executable on Windows and prepare the distribution.
REM IMPORTANT: PyInstaller does NOT cross-compile. Run this ON Windows to get a
REM Windows .exe.

python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :error

if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

pyinstaller stm32flasher.spec
if errorlevel 1 goto :error

REM Place the editable files NEXT TO the single .exe (in dist\)
copy configuration.cfg dist\ >nul
mkdir dist\firmware >nul 2>&1
echo Put your binary here and point [firmware] path in configuration.cfg > dist\firmware\README.txt

echo.
echo Done. Distribute the whole dist\ folder:
echo   dist\stm32flasher.exe   (the single executable)
echo   dist\configuration.cfg  (editable)
echo   dist\firmware\          (your binary)
goto :eof

:error
echo Build failed.
exit /b 1
