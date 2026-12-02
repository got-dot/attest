@echo off
rem attest - evidence extraction and attestation (Windows). et is an alias.
pushd "%~dp0" >nul
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m scripts.cli %*
) else (
  python -m scripts.cli %*
)
set RC=%ERRORLEVEL%
popd >nul
exit /b %RC%
