@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto nopython

echo [1/4] PyInstaller...
py -m pip install --upgrade pyinstaller pystray pillow
if errorlevel 1 goto fail

echo [2/4] Building SDM.exe...
py make_version_info.py
if errorlevel 1 goto fail
py -m PyInstaller --noconfirm --version-file version_info.txt --windowed --onedir --name SDM --icon logo.ico --hidden-import pystray._win32 downloader.pyw
if errorlevel 1 goto fail

echo [3/4] Inno Setup...
call :findiscc
if defined ISCC goto make
winget install -e --id JRSoftware.InnoSetup
call :findiscc
if not defined ISCC goto fail

:make
echo [4/4] Building the installer...
"%ISCC%" installer.iss
if errorlevel 1 goto fail
echo.
echo Done: Output\SDM-Setup.exe
start "" explorer Output
pause
exit /b

:findiscc
set "ISCC="
for /d %%D in ("%ProgramFiles(x86)%\Inno Setup*" "%ProgramFiles%\Inno Setup*" "%LOCALAPPDATA%\Programs\Inno Setup*") do if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
exit /b

:nopython
echo Installing Python...
winget install -e --id Python.Python.3.13
echo Close this window and run BUILD.bat again.
pause
exit /b

:fail
echo.
echo Something went wrong. Take a screenshot of the text above.
pause
