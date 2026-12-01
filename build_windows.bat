@echo off
setlocal

where py >nul 2>nul
if errorlevel 1 (
    echo Python 3.11 or newer with the Windows py launcher is required.
    exit /b 1
)

py -3 -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>nul
if errorlevel 1 (
    echo Python 3.11 or newer was not found. Install Python 3.11+ and retry.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 exit /b 1
)

".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 exit /b 1

if not exist "bin\ffmpeg.exe" powershell -NoProfile -ExecutionPolicy Bypass -File get_ffmpeg.ps1
if not exist "bin\ffprobe.exe" powershell -NoProfile -ExecutionPolicy Bypass -File get_ffmpeg.ps1
if not exist "bin\ffmpeg.exe" (
    echo Missing bin\ffmpeg.exe. Add FFmpeg and ffprobe binaries to bin\ first.
    exit /b 1
)
if not exist "bin\ffprobe.exe" (
    echo Missing bin\ffprobe.exe. Add FFmpeg and ffprobe binaries to bin\ first.
    exit /b 1
)

".venv\Scripts\pyinstaller.exe" --noconfirm --clean ClipForge.spec
exit /b %errorlevel%
