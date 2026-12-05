@echo off
title xmod Generator
cd /d "%~dp0"
if not exist "my_scripts" mkdir "my_scripts"
:menu
cls
echo ================================================
echo              xmod Generator 2.0
echo ================================================
echo.
echo   1 - Make a NEW MAP
echo   2 - Make a NEW MODEL
echo   3 - BUILD my script (map or model)
echo   4 - Build the EXAMPLE map  (de_xmod_valley)
echo   5 - Build the EXAMPLE models
echo   6 - Check my setup
echo   7 - PASTE a script (from an AI / chat) into a new file
echo   8 - Open my scripts folder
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
if "%choice%"=="7" goto paste
if "%choice%"=="8" goto openfolder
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
echo Your scripts (in the my_scripts folder):
set "found="
for %%f in ("my_scripts\*.xgs") do (
    echo     %%~nf
    set "found=1"
)
if not defined found (
    echo     - none yet -  Choose 7 to paste a script, or 1/2 to make a new one.
    echo.
    pause
    goto menu
)
echo.
set "name="
set /p name=Script name to build (without .xgs): 
if "%name%"=="" goto menu
if /i "%name:~-4%"==".xgs" set "name=%name:~0,-4%"
if not exist "my_scripts\%name%.xgs" (
    echo.
    echo There is no file my_scripts\%name%.xgs
    echo Type one of the names listed above, or choose 7 to paste a new script.
    echo.
    pause
    goto menu
)
call xmodgen.bat build "my_scripts\%name%.xgs" -p fast --install --preview
echo.
echo Results are in: my_scripts\build
echo The .bsp map is also copied into your cstrike\maps folder if it was found.
echo In Counter-Strike open the console and type:  map %name%
pause
goto menu

:exmap
call xmodgen.bat build examples\maps\de_xmod_valley.xgs -p fast --install --preview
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

:paste
echo.
set "name="
set /p name=Name for the new script (example: de_mymap or v_myknife): 
if "%name%"=="" goto menu
if /i "%name:~-4%"==".xgs" set "name=%name:~0,-4%"
if exist "my_scripts\%name%.xgs" (
    echo my_scripts\%name%.xgs already exists - opening it.
) else (
    type nul > "my_scripts\%name%.xgs"
)
echo.
echo Notepad will open. PASTE the script, press Ctrl+S to save, then close Notepad.
start /wait notepad "my_scripts\%name%.xgs"
echo Saved. Now choose 3 and type:  %name%
pause
goto menu

:openfolder
start "" explorer "my_scripts"
goto menu

:doctor
call xmodgen.bat doctor
pause
goto menu
