@echo off
rem Starts Voice2Learn and keeps a record of the test, to find out what went wrong. Only for your own tests.
rem The record stays in the "recordings" folder on this computer. Delete that folder whenever you like.
cd /d "%~dp0"
curl -s -o nul http://localhost:8420/api/ready
if not errorlevel 1 (
  echo Voice2Learn is already open. Close its black window first, then run test.cmd again.
  pause
  exit /b 1
)
echo This test will be recorded on this computer only: what was heard, said and shown.
choice /c YN /m "Keep the sound of your voice too? It helps with mix-ups such as submit and summit"
if errorlevel 2 (set V2L_RECORD=text) else (set V2L_RECORD=sound)
call start.cmd
