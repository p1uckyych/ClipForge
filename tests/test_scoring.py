import numpy as np
import pytest

from clipforge.scoring import (
    ClipRange,
    align_boundaries,
    auto_ranges,
    equal_ranges,
    parse_manual_ranges,
    parse_time,
)


def test_timecodes_and_manual_ranges():
    assert parse_time("00:01:20.5") == 80.5
    clips = parse_manual_ranges("00:00:10-00:00:20\n00:00:30-00:00:40", 60)
    assert [(clip.start, clip.end) for clip in clips] == [(10, 20), (30, 40)]
    with pytest.raises(ValueError):
        parse_manual_ranges("00:00:10-00:00:70", 60)
    with pytest.raises(ValueError):
        parse_time("00:60:00")


def test_equal_segments_and_too_short_tail():
    clips = equal_ranges(65, 30)
    assert [(clip.start, clip.end) for clip in clips] == [(0, 30), (30, 60), (60, 65)]


def test_auto_selection_skips_overlapping_windows():
    clips = auto_ranges(
        duration=100,
        clip_length=20,
        audio_samples=np.ones(800_000, dtype=np.float32),
        sample_rate=8000,
        subtitles=[],
        scenes=[25, 50, 75],
        silences=[],
        keywords=[],
        weights={},
        count=3,
    )
    assert len(clips) == 3
    assert all(left.end <= right.start for left, right in zip(clips, clips[1:]))


def test_auto_selection_accepts_video_without_audio_samples():
    clips = auto_ranges(
        duration=30,
        clip_length=20,
        audio_samples=[],
        sample_rate=8000,
        subtitles=[],
        scenes=[],
        silences=[],
        keywords=[],
        weights={},
        count=1,
    )
    assert len(clips) == 1


def test_boundary_alignment_uses_nearby_silence():
    result = align_boundaries(
        ClipRange(10.2, 20.2, 1.0),
        30,
        [(9.5, 10.5), (19.8, 20.6)],
        [],
    )
    assert result.start == 10.5
    assert result.end == 19.8
