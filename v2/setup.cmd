@echo off
rem Sets up Voice2Learn. Needs Python 3.11 or newer, Ollama and the internet. Safe to run again.
cd /d "%~dp0"
where ollama >nul 2>nul || (echo Install Ollama from https://ollama.com first. & goto failed)
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || python -m venv .venv || goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto failed

if not exist models mkdir models
set FROM=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
for %%f in (kokoro-v1.0.onnx voices-v1.0.bin) do if not exist models\%%f (
  echo Downloading %%f
  curl -L --fail -o models\%%f.part %FROM%/%%f || goto failed
  move /y models\%%f.part models\%%f >nul
)
echo Downloading speech recognition
.venv\Scripts\python.exe -c "from faster_whisper import download_model; download_model('small')" || goto failed
echo Downloading the language model
curl -s -o nul http://127.0.0.1:11434/api/version
if errorlevel 1 start "Ollama" /min ollama serve
ollama pull gemma3:4b || goto failed
echo.
echo Done. Double-click start.cmd to use Voice2Learn. It no longer needs the internet.
pause
exit /b 0

:failed
echo.
echo Setup did not finish. Fix the problem above and run setup.cmd again.
pause
exit /b 1
