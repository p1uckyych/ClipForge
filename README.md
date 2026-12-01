# ClipForge

ClipForge is an offline-first Windows desktop application for finding and exporting vertical short clips. It uses FFmpeg for media processing and classical audio, subtitle, and scene-change scoring; it does not use LLMs, cloud AI services, or API keys.

## Run from source

1. Install Python 3.11 or newer.
2. Install FFmpeg and ffprobe into `bin/` (or put them on `PATH`).
3. Run `python -m pip install -r requirements.txt`.
4. Run `python app.py`.

The app also accepts local media files. URL downloads use yt-dlp and therefore require an internet connection. Existing YouTube subtitles are downloaded when available. Otherwise, load an SRT, VTT, or ASS file manually. Offline speech recognition (faster-whisper/Vosk), Piper TTS and Edge online voices are not included in this build. When there are no subtitles, rendering continues without captions and reports that in the log.

## Build a Windows executable

With Python 3.11+, `bin/ffmpeg.exe` and `bin/ffprobe.exe` present, run:

```bat
build_windows.bat
```

The distributable folder is `dist/ClipForge/`.

## Features

- Automatic scoring, equal segments, and manual `HH:MM:SS-HH:MM:SS` ranges.
- Subtitle-aware speech density and keyword scoring, plus audio energy, silence, and scene-cut signals.
- Vertical 9:16 output, optional banner image, optional ASS subtitle burn-in.
- Optional Windows SAPI TTS generated locally with pyttsx3, with voice selection, preview, rate and volume controls, mixed with source audio.
- Settings and keywords stored in the user's application data directory.

TTS and video download depend on optional system voices and the source website, respectively. FFmpeg is required for analysis and export.
