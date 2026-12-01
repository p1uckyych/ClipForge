from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        bundled = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        if (bundled / "bin").is_dir():
            return bundled
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def executable(name: str) -> str:
    local = _app_root() / "bin" / f"{name}.exe"
    if local.is_file():
        return str(local)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Не найден {name}.exe. Поместите его в папку bin рядом с приложением или добавьте в PATH.")


def _run(args: list[str], *, capture: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        args,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode:
        message = result.stderr.strip()[-3000:] if result.stderr else "неизвестная ошибка"
        raise RuntimeError(f"Ошибка {Path(args[0]).name}: {message}")
    return result


def probe(path: str | Path) -> dict:
    result = _run([
        executable("ffprobe"), "-v", "error", "-show_entries",
        "format=duration:stream=codec_type", "-of", "json", str(path),
    ])
    import json

    data = json.loads(result.stdout)
    return {
        "duration": float(data["format"]["duration"]),
        "has_audio": any(stream.get("codec_type") == "audio" for stream in data.get("streams", [])),
    }


def analyze_audio(path: str | Path, sample_rate: int = 8000) -> tuple[np.ndarray, list[tuple[float, float]]]:
    silence_result = subprocess.run(
        [executable("ffmpeg"), "-hide_banner", "-i", str(path), "-vn", "-af",
         "silencedetect=noise=-35dB:d=0.35", "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", check=False,
    )
    if silence_result.returncode:
        raise RuntimeError(f"Не удалось анализировать тишину: {silence_result.stderr[-2000:]}")
    pcm = subprocess.run(
        [executable("ffmpeg"), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
         "-ar", str(sample_rate), "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if pcm.returncode:
        raise RuntimeError(f"Не удалось извлечь аудио: {pcm.stderr.decode(errors='replace')[-2000:]}")
    samples = np.frombuffer(pcm.stdout, dtype="<f4").copy()
    text = silence_result.stderr
    starts = [float(value) for value in re.findall(r"silence_start:\s*([\d.]+)", text)]
    ends = [float(value) for value in re.findall(r"silence_end:\s*([\d.]+)", text)]
    duration = len(samples) / sample_rate
    silences = []
    for index, start in enumerate(starts):
        end = ends[index] if index < len(ends) else duration
        silences.append((start, end))
    return samples, silences


def detect_scenes(path: str | Path) -> list[float]:
    result = subprocess.run(
        [executable("ffmpeg"), "-hide_banner", "-i", str(path), "-vf",
         "select='gt(scene,0.30)',showinfo", "-an", "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Не удалось найти смены сцен: {result.stderr[-2000:]}")
    return [float(value) for value in re.findall(r"pts_time:([0-9.]+)", result.stderr)]


def download_url(url: str, folder: Path, log) -> tuple[Path, Path | None]:
    try:
        import yt_dlp
    except ImportError as error:
        raise RuntimeError("Для загрузки по ссылке установите yt-dlp: pip install yt-dlp") from error
    folder.mkdir(parents=True, exist_ok=True)
    options = {
        "format": "best[height<=1080]/best",
        "outtmpl": str(folder / "source.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["ru", "en"],
        "subtitlesformat": "json3/vtt/best",
        "merge_output_format": "mp4",
        "progress_hooks": [lambda item: log(f"Загрузка: {item.get('status', '')} " + str(item.get('_percent_str', '')).strip())],
    }
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=True)
    video = Path(downloader.prepare_filename(info))
    if not video.exists():
        candidates = [
            candidate for candidate in folder.glob("source.*")
            if candidate.suffix.lower() not in {".vtt", ".srt", ".json3", ".part", ".ytdl", ".description"}
        ]
        if candidates:
            video = max(candidates, key=lambda candidate: (candidate.suffix.lower() == ".mp4", candidate.stat().st_size))
    subtitle_files = [*folder.glob("source*.json3"), *folder.glob("source*.vtt"), *folder.glob("source*.srt")]
    subtitle_files.sort(key=lambda candidate: ("ru" not in candidate.name.lower(), candidate.suffix.lower() != ".json3"))
    subtitle = subtitle_files[0] if subtitle_files else None
    return video, subtitle


def export_clip(
    source: Path,
    output: Path,
    start: float,
    end: float,
    subtitle_ass: Path | None = None,
    banner: Path | None = None,
    voice: Path | None = None,
    has_audio: bool = True,
    original_volume: float = 0.25,
) -> None:
    duration = end - start
    args = [executable("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{duration:.3f}"]
    banner_index = voice_index = None
    next_index = 1
    if banner:
        args += ["-loop", "1", "-i", str(banner)]
        banner_index = next_index
        next_index += 1
    if voice:
        args += ["-i", str(voice)]
        voice_index = next_index

    simple_video = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
    complex_graph = []
    if banner_index is None and voice_index is None:
        if subtitle_ass:
            escaped = str(subtitle_ass.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
            simple_video += f",ass='{escaped}'"
        args += ["-vf", simple_video, "-map", "0:v:0"]
        video_map = None
    else:
        complex_graph.append(f"[0:v]{simple_video}[base]")
        if banner_index is not None:
            complex_graph.append(f"[{banner_index}:v]scale=920:-1[ban]")
            complex_graph.append("[base][ban]overlay=(W-w)/2:80:shortest=1[vbase]")
            video_label = "vbase"
        else:
            video_label = "base"
        if subtitle_ass:
            escaped = str(subtitle_ass.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
            complex_graph.append(f"[{video_label}]ass='{escaped}'[vout]")
            video_map = "[vout]"
        else:
            video_map = f"[{video_label}]"

    if voice_index is not None and has_audio:
        complex_graph.append(
            f"[0:a]volume={original_volume:.3f}[original];"
            f"[{voice_index}:a]volume=1.0[tts];"
            "[original][tts]amix=inputs=2:duration=longest:dropout_transition=2[aout]"
        )
        audio_map = "[aout]"
    elif voice_index is not None:
        complex_graph.append(f"[{voice_index}:a]volume=1.0[aout]")
        audio_map = "[aout]"
    elif banner_index is not None and has_audio:
        complex_graph.append("[0:a]anull[aout]")
        audio_map = "[aout]"
    else:
        audio_map = None

    if complex_graph:
        args += ["-filter_complex", ";".join(complex_graph), "-map", video_map]
    elif has_audio:
        args += ["-map", "0:a:0?"]
    if audio_map:
        args += ["-map", audio_map]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", "21",
             "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", "-t", f"{duration:.3f}", str(output)]
    _run(args)


def synthesize_sapi(
    text: str,
    destination: Path,
    rate: int = 175,
    voice_id: str = "",
    volume: float = 1.0,
) -> bool:
    if not text.strip():
        return False
    try:
        import pyttsx3
    except ImportError as error:
        raise RuntimeError("Для озвучки установите pyttsx3") from error
    engine = pyttsx3.init("sapi5")
    engine.setProperty("rate", int(rate))
    engine.setProperty("volume", max(0.0, min(1.0, float(volume))))
    if voice_id:
        engine.setProperty("voice", voice_id)
    engine.save_to_file(text, str(destination))
    engine.runAndWait()
    engine.stop()
    if not destination.exists() or destination.stat().st_size == 0:
        raise RuntimeError("Windows SAPI не создал аудиофайл озвучки")
    return True


def sapi_voices() -> list[tuple[str, str]]:
    try:
        import pyttsx3
    except ImportError as error:
        raise RuntimeError("Для списка голосов установите pyttsx3") from error
    engine = pyttsx3.init("sapi5")
    voices = [(voice.id, voice.name) for voice in engine.getProperty("voices")]
    engine.stop()
    return voices
