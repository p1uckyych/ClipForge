# Downloads ffmpeg.exe and ffprobe.exe into bin\ if they are missing.
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path bin | Out-Null
if ((Test-Path bin\ffmpeg.exe) -and (Test-Path bin\ffprobe.exe)) { Write-Host "FFmpeg already present"; exit 0 }
$url = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
$zip = Join-Path $env:TEMP "ffmpeg.zip"
$tmp = Join-Path $env:TEMP "ffmpeg_extract"
Invoke-WebRequest -Uri $url -OutFile $zip
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
Expand-Archive -Path $zip -DestinationPath $tmp
Copy-Item (Get-ChildItem $tmp -Recurse -Filter ffmpeg.exe | Select-Object -First 1).FullName bin\ffmpeg.exe
Copy-Item (Get-ChildItem $tmp -Recurse -Filter ffprobe.exe | Select-Object -First 1).FullName bin\ffprobe.exe
Write-Host "FFmpeg downloaded to bin\"
