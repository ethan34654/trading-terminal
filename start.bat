@echo off
cd /d "%~dp0"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /c:"127.0.0.1:8000 " ^| findstr LISTENING') do (
  echo The app is already running, so changes to its code won't show until it restarts.
  echo Press any key to stop the old one and start again, or close this window to cancel.
  pause >nul
  taskkill /f /pid %%p
)
echo Checking the app's packages. After an update this can take a few minutes.
python -m pip install --quiet --disable-pip-version-check --prefer-binary -r requirements.txt
if errorlevel 1 echo Some packages couldn't be installed, so parts of the app may not work. The rest starts anyway.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"
python -m uvicorn app:app
pause
