from __future__ import annotations

import numpy as np

from app.detection import sanitize_face_detection
from app.frame_quality import assess_frame_quality


def test_normal_lighting_has_no_environment_warning() -> None:
    result = assess_frame_quality(np.full((120, 160, 3), 120, dtype=np.uint8))

    assert result.valid is True
    assert result.warnings == ()


def test_dark_environment_is_reported() -> None:
    result = assess_frame_quality(np.full((120, 160, 3), 20, dtype=np.uint8))

    assert result.valid is True
    assert "dark_environment" in result.warnings


def test_strong_backlighting_is_reported_for_dark_face_and_bright_background() -> None:
    frame = np.full((120, 160, 3), 220, dtype=np.uint8)
    frame[30:90, 55:105] = 30
    face = sanitize_face_detection(
        x=55,
        y=30,
        width=50,
        height=60,
        confidence=0.9,
        timestamp=1.0,
        frame_width=160,
        frame_height=120,
    )
    assert face is not None

    result = assess_frame_quality(frame, selected_face=face)

    assert result.valid is True
    assert "strong_backlighting" in result.warnings
    assert result.background_luminance is not None
    assert result.subject_luminance is not None
    assert result.background_luminance > result.subject_luminance


def test_empty_frame_returns_structured_invalid_result() -> None:
    result = assess_frame_quality(np.empty((0, 0, 3), dtype=np.uint8))

    assert result.valid is False
    assert result.reason == "frame_unavailable"
    assert result.mean_luminance is None
