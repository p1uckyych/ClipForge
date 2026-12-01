from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from .subtitles import word_count


@dataclass(frozen=True)
class ClipRange:
    start: float
    end: float
    score: float = 0.0


def parse_time(value: str) -> float:
    parts = value.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"Неверный таймкод: {value}")
    hours, minutes, seconds = parts
    if int(minutes) >= 60 or not 0 <= float(seconds) < 60:
        raise ValueError(f"Неверный таймкод: {value}")
    result = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    if result < 0:
        raise ValueError(f"Неверный таймкод: {value}")
    return result


def parse_manual_ranges(text: str, duration: float) -> list[ClipRange]:
    result = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        match = re.fullmatch(r"\s*(\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s*-\s*(\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s*", line)
        if not match:
            raise ValueError(f"Строка {line_number}: используйте формат 00:01:20-00:02:05")
        start, end = map(parse_time, match.groups())
        if end <= start or end > duration:
            raise ValueError(f"Строка {line_number}: диапазон вне длительности видео")
        result.append(ClipRange(start, end))
    if not result:
        raise ValueError("Добавьте хотя бы один диапазон таймкодов")
    return result


def equal_ranges(duration: float, clip_length: float) -> list[ClipRange]:
    if duration <= 0 or clip_length <= 0:
        raise ValueError("Длительность видео и клипа должны быть больше нуля")
    return [
        ClipRange(start, min(start + clip_length, duration))
        for start in np.arange(0, duration, clip_length)
        if min(start + clip_length, duration) >= min(5.0, clip_length)
    ]


def _overlap_seconds(left: float, right: float, intervals: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(right, b) - max(left, a)) for a, b in intervals)


def _minmax(values: np.ndarray) -> np.ndarray:
    low, high = float(np.min(values)), float(np.max(values))
    return np.zeros_like(values) if high - low < 1e-9 else (values - low) / (high - low)


def auto_ranges(
    duration: float,
    clip_length: float,
    audio_samples: np.ndarray,
    sample_rate: int,
    subtitles: list[dict],
    scenes: list[float],
    silences: list[tuple[float, float]],
    keywords: list[str],
    weights: dict,
    count: int,
) -> list[ClipRange]:
    if duration <= 0 or clip_length <= 0 or count <= 0:
        raise ValueError("Укажите положительные длительности и количество клипов")
    audio_samples = np.asarray(audio_samples, dtype=np.float32)
    clip_length = min(clip_length, duration)
    step = max(1.0, min(5.0, clip_length / 5))
    starts = np.arange(0, max(0.01, duration - clip_length + 0.01), step)
    if not len(starts):
        starts = np.array([0.0])
    rms_values, peak_values, speech_values, scene_values = [], [], [], []
    for start in starts:
        end = min(start + clip_length, duration)
        i0, i1 = int(start * sample_rate), min(len(audio_samples), int(end * sample_rate))
        sample = audio_samples[i0:i1]
        if sample.size:
            rms_values.append(float(np.sqrt(np.mean(np.square(sample, dtype=np.float64)))))
            peak_values.append(float(np.quantile(np.abs(sample), 0.95)))
        else:
            rms_values.append(0.0)
            peak_values.append(0.0)
        speech_values.append(
            sum(word_count(item["text"]) * max(0.0, min(end, item["end"]) - max(start, item["start"])) / max(0.01, item["end"] - item["start"]) for item in subtitles if item["end"] > start and item["start"] < end)
            / max(1.0, end - start)
        )
        scene_values.append(sum(start < scene <= end for scene in scenes) / max(1.0, end - start))

    silence_ratio = np.array([
        _overlap_seconds(start, min(start + clip_length, duration), silences) / max(1.0, min(clip_length, duration - start))
        for start in starts
    ])
    keyword_scores = []
    normalized_keywords = [word.lower() for word in keywords if word.strip()]
    for start in starts:
        end = min(start + clip_length, duration)
        text = " ".join(item["text"].lower() for item in subtitles if item["end"] > start and item["start"] < end)
        keyword_scores.append(sum(text.count(keyword) for keyword in normalized_keywords))

    audio_score = (_minmax(np.array(rms_values)) + _minmax(np.array(peak_values))) / 2
    features = {
        "audio": audio_score,
        "speech": _minmax(np.array(speech_values)),
        "scene": _minmax(np.array(scene_values)),
        "keyword": _minmax(np.array(keyword_scores, dtype=float)),
        "silence": 1 - silence_ratio,
    }
    score = sum(float(weights.get(name + "_weight", 1.0)) * values for name, values in features.items())
    order = np.argsort(score)[::-1]
    chosen: list[ClipRange] = []
    for index in order:
        start = float(starts[index])
        end = min(start + clip_length, duration)
        if any(start < current.end and end > current.start for current in chosen):
            continue
        chosen.append(ClipRange(start, end, float(score[index])))
        if len(chosen) >= count:
            break
    return sorted(chosen, key=lambda clip: clip.start)


def align_boundaries(
    clip: ClipRange,
    duration: float,
    silences: list[tuple[float, float]],
    subtitles: list[dict],
    tolerance: float = 2.0,
) -> ClipRange:
    def nearest_pause(point: float) -> float | None:
        candidates = [p for a, b in silences for p in (a, b) if abs(p - point) <= tolerance]
        return min(candidates, key=lambda p: abs(p - point)) if candidates else None

    start, end = nearest_pause(clip.start), nearest_pause(clip.end)
    if start is None:
        starts = [item["start"] for item in subtitles if abs(item["start"] - clip.start) <= tolerance]
        start = min(starts, key=lambda p: abs(p - clip.start)) if starts else clip.start
    if end is None:
        ends = [item["end"] for item in subtitles if abs(item["end"] - clip.end) <= tolerance]
        end = min(ends, key=lambda p: abs(p - clip.end)) if ends else clip.end
    start = max(0.0, min(start, max(0.0, duration - 0.1)))
    end = max(start + 0.1, min(end, duration))
    return ClipRange(start, end, clip.score)
