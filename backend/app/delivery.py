from __future__ import annotations

import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class RenderStatsSnapshot:
    rendered_fps: float
    dropped_frames: int
    last_rendered_sequence: int | None


class RenderStatsTracker:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._window_start: float | None = None
        self._window_count = 0
        self._rendered_fps = 0.0
        self._dropped_frames = 0
        self._last_rendered_sequence: int | None = None

    def record(self, *, sequence: int, timestamp: float) -> RenderStatsSnapshot:
        with self._lock:
            if sequence == self._last_rendered_sequence:
                return self.snapshot()
            self._last_rendered_sequence = sequence

            if self._window_start is None:
                self._window_start = timestamp
                self._window_count = 1
            else:
                self._window_count += 1
                elapsed = timestamp - self._window_start
                if elapsed >= 1.0:
                    self._rendered_fps = self._window_count / elapsed
                    self._window_start = timestamp
                    self._window_count = 0
            return self.snapshot()

    def snapshot(self) -> RenderStatsSnapshot:
        with self._lock:
            return RenderStatsSnapshot(
                rendered_fps=self._rendered_fps,
                dropped_frames=self._dropped_frames,
                last_rendered_sequence=self._last_rendered_sequence,
            )
