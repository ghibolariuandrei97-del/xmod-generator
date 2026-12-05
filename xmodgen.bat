@echo off
rem xmod Generator launcher for Windows.
rem Usage: xmodgen build myscript.xgs   (add this folder to PATH to use it from anywhere)
setlocal
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
where python >nul 2>nul
if errorlevel 1 goto trypy
python -m xmodgen %*
goto done
:trypy
where py >nul 2>nul
if errorlevel 1 goto nopython
py -3 -m xmodgen %*
goto done
:nopython
echo Python 3.8 or newer was not found.
echo Install it from https://www.python.org/downloads/windows/ (the 32-bit "Windows installer (32-bit)"
echo works on 32-bit Windows 10) and tick "Add python.exe to PATH" in the installer.
exit /b 1
:done
endlocal & exit /b %errorlevel%
