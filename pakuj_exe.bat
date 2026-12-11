@echo off
chcp 65001 >nul
rem Buduje dist\CSDIP Sim.exe (Windows, Python 3.10+ z python.org, z zaznaczonym tcl/tk).
cd /d "%~dp0"
echo == Instaluje biblioteki ==
python -m pip install --upgrade pip pyinstaller
python -m pip install -r requirements.txt
if errorlevel 1 goto blad
echo == Buduje exe ==
python -m PyInstaller --noconfirm --clean "CSDIP Sim.spec"
if errorlevel 1 goto blad
if not exist "dist\dane" mkdir "dist\dane"
xcopy /E /I /Y "dane\logotypy\CZYTAJ.txt" "dist\dane\logotypy\" >nul 2>nul
xcopy /E /I /Y "dane\dzwieki\CZYTAJ.txt" "dist\dane\dzwieki\" >nul 2>nul
copy /Y "LICENSE" "dist\LICENSE.txt" >nul
rem model glosu Piper (CSDIP) obok exe
xcopy /E /I /Y "piper" "dist\piper\" >nul
echo.
echo Gotowe: dist\CSDIP Sim.exe
echo Ustawienia i nagrania beda w folderze dist\dane obok exe.
pause
exit /b 0
:blad
echo.
echo Cos poszlo nie tak - przewin wyzej, zeby zobaczyc blad.
pause
exit /b 1
