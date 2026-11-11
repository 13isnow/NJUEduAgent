@echo off
setlocal

set "HARNESS_DIR=%~dp0"
set "PYTHON=%HARNESS_DIR%.venv\Scripts\python.exe"
for %%I in ("%HARNESS_DIR%..") do set "FALLBACK_PYTHON=%%~fI\deepagents-demo\.venv\Scripts\python.exe"

if not exist "%PYTHON%" set "PYTHON=%FALLBACK_PYTHON%"

if not exist "%PYTHON%" (
  echo [ERROR] Python environment not found: %PYTHON%
  echo Run: py -3.14 -m venv .venv
  echo Then: .venv\Scripts\python.exe -m pip install -r requirements.txt
  exit /b 1
)

set "PYTHONIOENCODING=utf-8"
set "PYTHONPATH=%HARNESS_DIR%src;%HARNESS_DIR%deepagents\libs\deepagents"

if "%~1"=="" (
  "%PYTHON%" "%HARNESS_DIR%harness.py"
) else (
  "%PYTHON%" "%HARNESS_DIR%harness.py" --prompt "%~1"
)

exit /b %ERRORLEVEL%
