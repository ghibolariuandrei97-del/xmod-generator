@echo off
title xmod Generator
cd /d "%~dp0"
:menu
cls
echo ================================================
echo              xmod Generator 1.0
echo ================================================
echo.
echo   1 - Make a NEW MAP
echo   2 - Make a NEW MODEL
echo   3 - BUILD my script (map or model)
echo   4 - Build the EXAMPLE map  (de_xmod_dust)
echo   5 - Build the EXAMPLE models
echo   6 - Check my setup
echo   0 - Exit
echo.
set "choice="
set /p choice=Type a number and press Enter: 
if "%choice%"=="1" goto newmap
if "%choice%"=="2" goto newmodel
if "%choice%"=="3" goto build
if "%choice%"=="4" goto exmap
if "%choice%"=="5" goto exmodels
if "%choice%"=="6" goto doctor
if "%choice%"=="0" exit /b 0
goto menu

:newmap
echo.
set "name="
set /p name=Map name (example: de_mymap): 
if "%name%"=="" goto menu
if not exist "my_scripts" mkdir "my_scripts"
call xmodgen.bat new map %name% -o "my_scripts\%name%.xgs"
echo.
echo Your map script is: my_scripts\%name%.xgs
echo Opening it in Notepad. Change it, SAVE it, then choose 3 in the menu to build it.
start notepad "my_scripts\%name%.xgs"
pause
goto menu

:newmodel
echo.
set "name="
set /p name=Model name (example: w_mybox): 
if "%name%"=="" goto menu
if not exist "my_scripts" mkdir "my_scripts"
call xmodgen.bat new model %name% -o "my_scripts\%name%.xgs"
echo.
echo Your model script is: my_scripts\%name%.xgs
echo Opening it in Notepad. Change it, SAVE it, then choose 3 in the menu to build it.
start notepad "my_scripts\%name%.xgs"
pause
goto menu

:build
echo.
echo Your scripts:
dir /b "my_scripts\*.xgs" 2>nul
echo.
set "name="
set /p name=Script name to build (without .xgs): 
if "%name%"=="" goto menu
call xmodgen.bat build "my_scripts\%name%.xgs" -p fast --install --preview
echo.
echo Results are in: my_scripts\build
echo (maps are also copied into your cstrike\maps folder if it was found)
pause
goto menu

:exmap
call xmodgen.bat build examples\maps\de_xmod_dust.xgs -p fast --install --preview
echo.
echo Results are in: examples\maps\build
pause
goto menu

:exmodels
for %%f in (examples\models\*.xgs) do call xmodgen.bat build "%%f" --install --preview
echo.
echo Results are in: examples\models\build\models
pause
goto menu

:doctor
call xmodgen.bat doctor
pause
goto menu
