from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from enum import StrEnum


class ProcessingMode(StrEnum):
    fast = "Fast"
    balanced = "Balanced"
    accurate = "Accurate"
    adaptive = "Adaptive"


@dataclass(frozen=True)
class RuntimeSettings:
    active_mode: ProcessingMode = ProcessingMode.balanced
    jpeg_quality: int = 80
    metrics_update_hz: float = 10.0
    mjpeg_max_fps: float = 20.0
    yaw_correction_enabled: bool = True


@dataclass(frozen=True)
class RuntimeSettingsPatch:
    active_mode: ProcessingMode | None = None
    jpeg_quality: int | None = None
    metrics_update_hz: float | None = None
    mjpeg_max_fps: float | None = None
    yaw_correction_enabled: bool | None = None


class RuntimeSettingsManager:
    def __init__(self, initial: RuntimeSettings | None = None) -> None:
        self._settings = initial or RuntimeSettings()
        self._lock = threading.RLock()

    def snapshot(self) -> RuntimeSettings:
        with self._lock:
            return self._settings

    def update(self, patch: RuntimeSettingsPatch) -> RuntimeSettings:
        with self._lock:
            next_settings = self._settings
            if patch.active_mode is not None:
                next_settings = replace(next_settings, active_mode=patch.active_mode)
            if patch.jpeg_quality is not None:
                next_settings = replace(
                    next_settings,
                    jpeg_quality=max(30, min(95, int(patch.jpeg_quality))),
                )
            if patch.metrics_update_hz is not None:
                next_settings = replace(
                    next_settings,
                    metrics_update_hz=max(1.0, min(30.0, float(patch.metrics_update_hz))),
                )
            if patch.mjpeg_max_fps is not None:
                next_settings = replace(
                    next_settings,
                    mjpeg_max_fps=max(1.0, min(30.0, float(patch.mjpeg_max_fps))),
                )
            if patch.yaw_correction_enabled is not None:
                next_settings = replace(
                    next_settings,
                    yaw_correction_enabled=patch.yaw_correction_enabled,
                )
            self._settings = next_settings
            return self._settings
