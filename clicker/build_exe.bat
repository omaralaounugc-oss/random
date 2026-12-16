@echo off
setlocal
cd /d "%~dp0"
title Building AutoClicker.exe

set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY goto :nopython

echo [1/3] Installing PyInstaller...
%PY% -m pip install --upgrade pyinstaller || goto :fail

echo [2/3] Building AutoClicker.exe ...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name AutoClicker --icon icon.ico --add-data "icon.ico;." autoclicker.py || goto :fail

echo [3/3] Cleaning up...
copy /y dist\AutoClicker.exe AutoClicker.exe >nul
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
del AutoClicker.spec 2>nul

echo.
echo Done! AutoClicker.exe is now in this folder. You can move it anywhere.
explorer /select,"%~dp0AutoClicker.exe"
pause
exit /b 0

:nopython
echo Python was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this again.
pause
exit /b 1

:fail
echo.
echo The build failed - see the messages above.
pause
exit /b 1
