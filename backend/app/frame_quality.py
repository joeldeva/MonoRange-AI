from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.detection import FaceDetection


@dataclass(frozen=True)
class FrameQualityResult:
    valid: bool
    mean_luminance: float | None
    contrast: float | None
    subject_luminance: float | None
    background_luminance: float | None
    warnings: tuple[str, ...]
    reason: str | None


def assess_frame_quality(
    frame_bgr: np.ndarray | None,
    *,
    selected_face: FaceDetection | None = None,
    dark_luminance_threshold: float = 45.0,
    backlight_background_threshold: float = 140.0,
    backlight_subject_threshold: float = 90.0,
    backlight_delta_threshold: float = 55.0,
) -> FrameQualityResult:
    """Estimate coarse lighting warnings from a bounded, downsampled frame view."""
    if (
        frame_bgr is None
        or not isinstance(frame_bgr, np.ndarray)
        or frame_bgr.ndim < 2
        or frame_bgr.shape[0] <= 0
        or frame_bgr.shape[1] <= 0
        or frame_bgr.size == 0
    ):
        return FrameQualityResult(False, None, None, None, None, (), "frame_unavailable")

    height, width = frame_bgr.shape[:2]
    stride = max(1, math.ceil(max(height, width) / 160))
    sampled = frame_bgr[::stride, ::stride]
    if sampled.ndim == 2:
        luminance = sampled.astype(np.float32)
    elif sampled.shape[2] >= 3:
        pixels = sampled[:, :, :3].astype(np.float32)
        luminance = pixels[:, :, 0] * 0.114 + pixels[:, :, 1] * 0.587 + pixels[:, :, 2] * 0.299
    else:
        return FrameQualityResult(False, None, None, None, None, (), "invalid_frame_channels")

    if luminance.size == 0 or not np.isfinite(luminance).all():
        return FrameQualityResult(False, None, None, None, None, (), "invalid_luminance")

    mean_luminance = float(np.mean(luminance))
    contrast = float(np.std(luminance))
    subject_mask = np.zeros(luminance.shape, dtype=bool)
    if selected_face is not None:
        left = max(0, min(luminance.shape[1], int(selected_face.x / stride)))
        top = max(0, min(luminance.shape[0], int(selected_face.y / stride)))
        right = max(
            left + 1,
            min(luminance.shape[1], math.ceil((selected_face.x + selected_face.width) / stride)),
        )
        bottom = max(
            top + 1,
            min(luminance.shape[0], math.ceil((selected_face.y + selected_face.height) / stride)),
        )
        subject_mask[top:bottom, left:right] = True
    else:
        top = luminance.shape[0] // 4
        bottom = max(top + 1, luminance.shape[0] - top)
        left = luminance.shape[1] // 4
        right = max(left + 1, luminance.shape[1] - left)
        subject_mask[top:bottom, left:right] = True

    subject_values = luminance[subject_mask]
    background_values = luminance[~subject_mask]
    subject_luminance = (
        float(np.mean(subject_values)) if subject_values.size > 0 else mean_luminance
    )
    background_luminance = (
        float(np.mean(background_values)) if background_values.size > 0 else mean_luminance
    )

    warnings: list[str] = []
    if mean_luminance < dark_luminance_threshold:
        warnings.append("dark_environment")
    if (
        background_luminance >= backlight_background_threshold
        and subject_luminance <= backlight_subject_threshold
        and background_luminance - subject_luminance >= backlight_delta_threshold
    ):
        warnings.append("strong_backlighting")

    return FrameQualityResult(
        valid=True,
        mean_luminance=round(mean_luminance, 2),
        contrast=round(contrast, 2),
        subject_luminance=round(subject_luminance, 2),
        background_luminance=round(background_luminance, 2),
        warnings=tuple(warnings),
        reason=None,
    )
