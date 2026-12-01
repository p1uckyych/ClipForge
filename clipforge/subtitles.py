from __future__ import annotations

import json
import re
from pathlib import Path

import pysubs2


def load_subtitles(path: str | Path) -> list[dict]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".json3":
        return _load_json3(path)
    subs = pysubs2.load(str(path), encoding="utf-8")
    return [
        {"start": event.start / 1000, "end": event.end / 1000, "text": _clean(event.text)}
        for event in subs
        if event.end > event.start and _clean(event.text)
    ]


def _load_json3(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    result = []
    for event in data.get("events", []):
        parts = [segment.get("utf8", "") for segment in event.get("segs", [])]
        text = _clean("".join(parts))
        start = event.get("tStartMs", 0) / 1000
        duration = event.get("dDurationMs", 0) / 1000
        if text and duration > 0:
            result.append({"start": start, "end": start + duration, "text": text})
    return result


def _clean(text: str) -> str:
    text = re.sub(r"\{\\[^}]*\}", "", text)
    return re.sub(r"<[^>]+>", "", text).replace("\\N", " ").strip()


def word_count(text: str) -> int:
    return len(re.findall(r"[\w'-]+", text, flags=re.UNICODE))


def make_clip_ass(events: list[dict], start: float, end: float, destination: Path) -> bool:
    selected = [e for e in events if e["end"] > start and e["start"] < end]
    if not selected:
        return False
    subs = pysubs2.SSAFile()
    subs.info["PlayResX"] = "1080"
    subs.info["PlayResY"] = "1920"
    style = subs.styles["Default"]
    style.fontname = "Arial"
    style.fontsize = 62
    style.bold = True
    style.outline = 4
    style.shadow = 1
    style.alignment = 2
    style.marginv = 220
    for item in selected:
        left = max(item["start"], start)
        right = min(item["end"], end)
        if right <= left:
            continue
        subs.events.append(
            pysubs2.SSAEvent(
                start=max(0, round((left - start) * 1000)),
                end=max(1, round((right - start) * 1000)),
                text=item["text"].replace("\n", r"\N"),
            )
        )
    if not subs.events:
        return False
    subs.save(str(destination))
    return True
