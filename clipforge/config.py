from __future__ import annotations

import os
from pathlib import Path

import yaml


APP_NAME = "ClipForge"


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / ".config"
    folder = root / APP_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def load_settings() -> dict:
    path = app_data_dir() / "settings.yaml"
    defaults = {
        "audio_weight": 1.0,
        "speech_weight": 1.0,
        "scene_weight": 0.7,
        "keyword_weight": 0.5,
        "silence_weight": 1.0,
        "keywords": ["важно", "секрет", "почему", "лучший", "ошибка"],
        "tts_enabled": False,
        "tts_rate": 175,
        "tts_voice": "",
        "tts_volume": 1.0,
        "original_volume": 0.25,
    }
    if not path.exists():
        return defaults
    with path.open("r", encoding="utf-8") as file:
        stored = yaml.safe_load(file) or {}
    if not isinstance(stored, dict):
        raise ValueError(f"Некорректный файл настроек: {path}")
    return {**defaults, **stored}


def save_settings(settings: dict) -> None:
    path = app_data_dir() / "settings.yaml"
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(settings, file, allow_unicode=True, sort_keys=False)


def keyword_file() -> Path:
    path = app_data_dir() / "keywords.txt"
    if not path.exists():
        path.write_text("\n".join(load_settings()["keywords"]) + "\n", encoding="utf-8")
    return path
