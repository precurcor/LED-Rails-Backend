@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" goto ready
where py >nul 2>nul
if errorlevel 1 goto plain
py -3 -m venv .venv
if not errorlevel 1 goto ready
:plain
python -m venv .venv
if errorlevel 1 goto missing
:ready
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys;sys.exit(sys.version_info[:2] < (3,11))"
if errorlevel 1 goto missing
"%PY%" -c "import tzdata,google.transit.gtfs_realtime_pb2" >nul 2>nul
if not errorlevel 1 goto menu
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto failed
:menu
echo.
echo   Victorian Train Tracker   R9
echo.
echo   1   Open Studio with Timetable and Live API controls
echo   2   Start with live feeds using your Transport Victoria key
echo   3   Download and prepare a new timetable
echo   4   Build firmware with PlatformIO (no upload)
echo   5   Exit
echo.
choice /C 12345 /N /D 1 /T 5 /M "Choose 1 to 5 or wait to open Studio  "
if errorlevel 5 exit /b
if errorlevel 4 goto build
if errorlevel 3 goto refresh
if errorlevel 2 goto live
"%PY%" start.py
goto done
:live
"%PY%" start.py --live
goto done
:refresh
"%PY%" start.py --refresh
goto done
:build
"%PY%" -m pip install "platformio>=6.1,<7"
if errorlevel 1 goto failed
"%PY%" start.py --build
goto done
:missing
echo Install 64-bit Python 3.11 or newer, then try again.
goto failed
:done
if errorlevel 1 goto failed
echo Finished.
pause
exit /b 0
:failed
echo Could not finish. See the message above. The standalone HTML still works offline.
pause
exit /b 1
