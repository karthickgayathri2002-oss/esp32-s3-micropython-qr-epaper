@echo off
REM Copies the project to the ESP32-S3 (MicroPython), restarts it, and shows its output.
REM Usage:   upload.bat COM12        (or just: upload.bat   to auto-detect the port)
REM Needs:   py -m pip install mpremote

set PORT=%1
if "%PORT%"=="" set PORT=auto
cd /d "%~dp0"

REM Use "py" (Windows Python launcher) if "python" isn't available
set PY=python
py --version >nul 2>&1 && set PY=py

set TRY=1
:upload
echo Uploading files to %PORT% (attempt %TRY% of 3) ...
%PY% -m mpremote connect %PORT% cp main.py config.py epd3in52.py qr.py font8.py font12.py font16.py font20.py font24.py : + reset
if not errorlevel 1 goto uploaded
if %TRY% GEQ 3 goto failed
set /a TRY+=1
echo The board was busy (probably refreshing the screen). Retrying in 5 seconds...
timeout /t 5 >nul
goto upload

:failed
echo.
echo Upload failed. Try:
echo   1. Close Thonny / Arduino Serial Monitor / other mpremote windows
echo   2. %PY% -m mpremote connect %PORT% repl   then press Ctrl+C until you see ^>^>^>, then Ctrl+]
echo   3. Run upload.bat again. Check the port with:  %PY% -m mpremote devs
exit /b 1

:uploaded

echo.
echo Files uploaded, board restarting...
timeout /t 4 >nul
echo Showing the board's output. Press Ctrl+] to exit.
%PY% -m mpremote connect %PORT% repl
