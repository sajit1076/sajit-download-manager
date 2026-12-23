@echo off
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw downloader.pyw & exit /b)
echo Installing Python...
winget install -e --id Python.Python.3.13
echo.
echo When it finishes, close this window and run START.bat again.
pause
