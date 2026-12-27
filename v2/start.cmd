@echo off
rem Starts Voice2Learn and opens it in the browser. Close this window to stop it.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Voice2Learn is not set up yet. Run setup.cmd first.
  pause
  exit /b 1
)
curl -s -o nul http://localhost:8420/api/ready
if not errorlevel 1 (
  echo Voice2Learn is already running.
  start "" http://localhost:8420
  exit /b 0
)
curl -s -o nul http://127.0.0.1:11434/api/version
if errorlevel 1 start "Ollama" /min ollama serve
rem Opens the page as soon as the app answers.
start "" /b cmd /c "(for /l %%i in (1,1,60) do @curl -s -o nul http://localhost:8420/api/ready && start http://localhost:8420 && exit) & exit"
.venv\Scripts\python.exe -m server.main
pause
