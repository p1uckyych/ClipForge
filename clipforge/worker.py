from __future__ import annotations

import re
import tempfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .media import analyze_audio, detect_scenes, download_url, export_clip, probe, synthesize_sapi
from .scoring import align_boundaries, auto_ranges, equal_ranges, parse_manual_ranges
from .subtitles import make_clip_ass


class RenderWorker(QThread):
    log_message = Signal(str)
    progress = Signal(int)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, options: dict):
        super().__init__()
        self.options = options

    def log(self, text: str) -> None:
        self.log_message.emit(text)

    def run(self) -> None:
        try:
            result = self._render()
            self.completed.emit(result)
        except Exception as error:
            self.failed.emit(str(error))

    def _render(self) -> str:
        options = self.options
        output_dir = Path(options["output_dir"]).expanduser()
        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="clipforge-") as temp_name:
            temp = Path(temp_name)
            source_value = options["source"].strip()
            if re.match(r"^https?://", source_value, flags=re.IGNORECASE):
                self.log("Скачиваю видео и доступные субтитры через yt-dlp…")
                source, downloaded_subs = download_url(source_value, temp, self.log)
            else:
                source = Path(source_value).expanduser().resolve()
                if not source.is_file():
                    raise FileNotFoundError(f"Файл не найден: {source}")
                downloaded_subs = None

            info = probe(source)
            duration = info["duration"]
            self.log(f"Источник: {source.name}, длительность {duration:.1f} сек.")
            subtitle_path = downloaded_subs or (Path(options["subtitle"]) if options.get("subtitle") else None)
            subtitle_events = []
            if subtitle_path:
                try:
                    from .subtitles import load_subtitles
                    subtitle_events = load_subtitles(subtitle_path)
                    self.log(f"Загружено фраз субтитров: {len(subtitle_events)}")
                except Exception as error:
                    self.log(f"Не удалось прочитать субтитры ({error}); экспортирую без них.")
            else:
                self.log("Субтитры не найдены — ролики будут экспортированы без субтитров.")

            mode = options["mode"]
            if mode == "Равные части":
                clips = equal_ranges(duration, options["clip_length"])
            elif mode == "Вручную":
                clips = parse_manual_ranges(options["manual_ranges"], duration)
            else:
                if info["has_audio"]:
                    self.log("Анализирую энергию аудио и тишину…")
                    samples, silences = analyze_audio(source)
                else:
                    samples, silences = [], []
                    self.log("В исходнике нет аудиодорожки.")
                self.log("Анализирую смены сцен…")
                scenes = detect_scenes(source)
                self.log(f"Найдено смен сцен: {len(scenes)}")
                clips = auto_ranges(
                    duration, options["clip_length"], samples, 8000, subtitle_events,
                    scenes, silences, options["settings"].get("keywords", []),
                    options["settings"], options["clip_count"],
                )
            if not clips:
                raise ValueError("Не удалось сформировать клипы из выбранного диапазона")

            if options.get("align"):
                clips = [align_boundaries(clip, duration, silences if mode == "Авто (по оценке)" else [], subtitle_events) for clip in clips]
            self.log(f"Будет создано клипов: {len(clips)}")
            for index, clip in enumerate(clips, start=1):
                base_name = f"clip_{index:02d}_{int(clip.start // 60):02d}-{int(clip.start % 60):02d}"
                ass_path = temp / f"{base_name}.ass"
                if not make_clip_ass(subtitle_events, clip.start, clip.end, ass_path):
                    ass_path = None
                voice_path = None
                if options.get("tts_enabled"):
                    speech_source = options["tts_source"]
                    if speech_source == "Субтитры клипа":
                        text = " ".join(
                            event["text"] for event in subtitle_events
                            if event["end"] > clip.start and event["start"] < clip.end
                        )
                    elif speech_source == "Заголовок клипа":
                        text = f"Клип {index}"
                    else:
                        text = options["script"]
                    if text.strip():
                        voice_path = temp / f"{base_name}_voice.wav"
                        self.log(f"Создаю озвучку для клипа {index} через Windows SAPI…")
                        if not synthesize_sapi(
                            text,
                            voice_path,
                            options["settings"].get("tts_rate", 175),
                            options["settings"].get("tts_voice", ""),
                            options["settings"].get("tts_volume", 1.0),
                        ):
                            voice_path = None
                    else:
                        self.log(f"Текст для озвучки клипа {index} пуст — пропускаю TTS.")
                output_path = output_dir / f"{base_name}.mp4"
                self.log(f"Экспорт {index}/{len(clips)}: {clip.start:.1f}–{clip.end:.1f} сек.")
                export_clip(
                    source, output_path, clip.start, clip.end, ass_path,
                    Path(options["banner"]) if options.get("banner") else None,
                    voice_path, info["has_audio"],
                    float(options["settings"].get("original_volume", 0.25)),
                )
                self.progress.emit(round(index * 100 / len(clips)))
            return str(output_dir)
