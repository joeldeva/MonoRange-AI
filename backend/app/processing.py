from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.camera import CameraManager
from app.detection import (
    DetectionResult,
    DetectorMetrics,
    DetectorMetricsTracker,
    FaceDetector,
    NullFaceDetector,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProcessingStatus:
    state: str
    camera_state: str
    detector_loaded: bool
    last_error: str | None
    processed_frame_count: int
    last_frame_sequence: int | None
    metrics: DetectorMetrics
    latest_result: DetectionResult | None
    frame_interval: int = 1
    dropped_frames: int = 0


class FaceProcessingService:
    def __init__(
        self,
        *,
        camera_manager: CameraManager,
        detector: FaceDetector | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        idle_sleep_seconds: float = 0.01,
    ) -> None:
        self._camera_manager = camera_manager
        self._detector = detector or NullFaceDetector()
        self._sleep = sleep_fn
        self._idle_sleep_seconds = idle_sleep_seconds
        self._metrics_tracker = DetectorMetricsTracker()
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._latest_result: DetectionResult | None = None
        self._last_error: str | None = None
        self._processed_frame_count = 0
        self._last_frame_sequence: int | None = None
        self._state = "stopped"
        self._frame_interval = 1
        self._dropped_frames = 0

    def set_detector(self, detector: FaceDetector) -> None:
        with self._lock:
            old_detector = self._detector
            self._detector = detector
        old_detector.close()

    def set_frame_interval(self, interval: int) -> None:
        with self._lock:
            self._frame_interval = max(1, int(interval))

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._state = "running"
            self._thread = threading.Thread(
                target=self._run,
                name="monorange-face-processing",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._state = "stopping"
            self._stop_event.set()
            thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2.0)
        with self._lock:
            self._state = "stopped"
            self._thread = None
        self._detector.close()

    def status(self) -> ProcessingStatus:
        camera_status = self._camera_manager.status()
        with self._lock:
            return ProcessingStatus(
                state=self._state,
                camera_state=camera_status.state,
                detector_loaded=not isinstance(self._detector, NullFaceDetector),
                last_error=self._last_error,
                processed_frame_count=self._processed_frame_count,
                last_frame_sequence=self._last_frame_sequence,
                metrics=self._metrics_tracker.snapshot(),
                latest_result=self._latest_result,
                frame_interval=self._frame_interval,
                dropped_frames=self._dropped_frames,
            )

    def _run(self) -> None:
        while not self._stop_event.is_set():
            snapshot = self._camera_manager.latest_frame()
            if snapshot is None:
                self._sleep(self._idle_sleep_seconds)
                continue
            if snapshot.sequence == self._last_frame_sequence:
                self._sleep(self._idle_sleep_seconds)
                continue
            with self._lock:
                frame_interval = self._frame_interval
                if self._last_frame_sequence is not None:
                    self._dropped_frames += max(
                        0,
                        snapshot.sequence - self._last_frame_sequence - 1,
                    )
            if snapshot.sequence % frame_interval != 0:
                with self._lock:
                    self._last_frame_sequence = snapshot.sequence
                self._sleep(self._idle_sleep_seconds)
                continue

            try:
                result = self._detector.detect(snapshot.frame, timestamp=snapshot.timestamp)
                metrics = self._metrics_tracker.update(result)
                with self._lock:
                    self._latest_result = result
                    self._last_error = None
                    self._processed_frame_count += 1
                    self._last_frame_sequence = snapshot.sequence
                logger.debug(
                    "face_detection_processed faces=%s inference_ms=%s",
                    metrics.detected_faces,
                    metrics.inference_time_ms,
                )
            except Exception as exc:  # pragma: no cover - defensive service isolation
                logger.exception("face_detection_failed")
                with self._lock:
                    self._last_error = str(exc)
                self._sleep(self._idle_sleep_seconds)
