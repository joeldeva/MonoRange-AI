from __future__ import annotations

import logging
import platform
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np

logger = logging.getLogger(__name__)

try:
    import cv2
except Exception:  # pragma: no cover - exercised only when OpenCV is unavailable
    cv2 = None  # type: ignore[assignment]


class CaptureProtocol(Protocol):
    def isOpened(self) -> bool: ...

    def read(self) -> tuple[bool, np.ndarray | None]: ...

    def release(self) -> None: ...

    def set(self, prop_id: int, value: float) -> bool: ...

    def get(self, prop_id: int) -> float: ...


CaptureFactory = Callable[[int, int], CaptureProtocol]
SleepFn = Callable[[float], None]
ClockFn = Callable[[], float]


@dataclass(frozen=True)
class CameraConfig:
    index: int = 0
    width: int | None = None
    height: int | None = None
    fps: float | None = None


@dataclass(frozen=True)
class FrameSnapshot:
    sequence: int
    timestamp: float
    width: int
    height: int
    frame: np.ndarray

    def copy(self) -> FrameSnapshot:
        return FrameSnapshot(
            sequence=self.sequence,
            timestamp=self.timestamp,
            width=self.width,
            height=self.height,
            frame=self.frame.copy(),
        )


@dataclass(frozen=True)
class CameraRuntimeStatus:
    state: str
    selected_index: int | None
    requested_width: int | None
    requested_height: int | None
    requested_fps: float | None
    captured_frame_count: int
    camera_fps: float
    capture_failures: int
    latest_frame_timestamp: float | None
    latest_frame_width: int | None
    latest_frame_height: int | None
    backend_name: str | None
    last_error: str | None
    thread_alive: bool
    buffered_frame_count: int = 0
    consecutive_failures: int = 0


@dataclass(frozen=True)
class CameraProbeResult:
    index: int
    available: bool
    backend_name: str | None
    error: str | None = None


class CameraManager:
    def __init__(
        self,
        *,
        capture_factory: CaptureFactory | None = None,
        sleep_fn: SleepFn = time.sleep,
        clock_fn: ClockFn = time.monotonic,
        max_probe_index: int = 5,
        disconnect_backoff_seconds: float = 0.25,
        release_after_failures: int = 3,
        stop_join_timeout_seconds: float = 2.0,
        probe_cache_seconds: float = 5.0,
        browser_frame_timeout_seconds: float = 2.0,
    ) -> None:
        self._capture_factory = capture_factory or self._default_capture_factory
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._max_probe_index = max_probe_index
        self._disconnect_backoff_seconds = disconnect_backoff_seconds
        self._release_after_failures = max(1, release_after_failures)
        self._stop_join_timeout_seconds = max(0.01, stop_join_timeout_seconds)
        self._probe_cache_seconds = max(0.0, probe_cache_seconds)
        self._browser_frame_timeout_seconds = max(0.25, browser_frame_timeout_seconds)

        self._lock = threading.RLock()
        self._probe_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._capture: CaptureProtocol | None = None
        self._latest_frame: FrameSnapshot | None = None
        self._config = CameraConfig()

        self._state = "stopped"
        self._backend_name: str | None = None
        self._last_error: str | None = None
        self._captured_frame_count = 0
        self._capture_failures = 0
        self._camera_fps = 0.0
        self._consecutive_failures = 0
        self._probe_cache: tuple[CameraProbeResult, ...] | None = None
        self._probe_cache_timestamp: float | None = None
        self._source: str | None = None
        self._browser_started_at: float | None = None

    def list_cameras(self) -> list[CameraProbeResult]:
        with self._probe_lock:
            now = self._clock()
            with self._lock:
                thread_alive = bool(self._thread and self._thread.is_alive())
                selected_index = self._config.index
                backend_name = self._backend_name
                cached = self._probe_cache
                cache_timestamp = self._probe_cache_timestamp
                source = self._source

            if source == "browser":
                return [
                    CameraProbeResult(
                        index=selected_index,
                        available=True,
                        backend_name="browser",
                    )
                ]

            # Opening DirectShow devices while another thread is reading one is unsafe on
            # some Windows camera drivers. During capture, report the active device and use
            # any prior discovery results instead of touching native camera handles.
            if thread_alive:
                if cached is None:
                    return [
                        CameraProbeResult(
                            index=selected_index,
                            available=True,
                            backend_name=backend_name,
                        )
                    ]
                return [
                    CameraProbeResult(
                        index=result.index,
                        available=result.available or result.index == selected_index,
                        backend_name=(
                            backend_name if result.index == selected_index else result.backend_name
                        ),
                        error=None if result.index == selected_index else result.error,
                    )
                    for result in cached
                ]

            if (
                cached is not None
                and cache_timestamp is not None
                and now - cache_timestamp < self._probe_cache_seconds
            ):
                return list(cached)

            results: list[CameraProbeResult] = []
            for index in range(self._max_probe_index + 1):
                capture, discovered_backend, error = self._open_capture(
                    index, CameraConfig(index=index)
                )
                available = capture is not None
                if capture is not None:
                    try:
                        capture.release()
                    except Exception:
                        logger.warning("camera_probe_release_failed index=%s", index, exc_info=True)
                results.append(
                    CameraProbeResult(
                        index=index,
                        available=available,
                        backend_name=discovered_backend,
                        error=error,
                    )
                )
            with self._lock:
                self._probe_cache = tuple(results)
                self._probe_cache_timestamp = now
            return results

    def start(self, config: CameraConfig) -> CameraRuntimeStatus:
        with self._lock:
            browser_active = self._source == "browser"
        if browser_active:
            self.stop()

        with self._lock:
            if self._thread and self._thread.is_alive():
                return self.status()

            self._config = config
            self._latest_frame = None
            self._captured_frame_count = 0
            self._capture_failures = 0
            self._camera_fps = 0.0
            self._consecutive_failures = 0
            self._last_error = None
            self._backend_name = None
            self._source = "opencv"
            self._browser_started_at = None
            self._state = "starting"
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._capture_loop, name="monorange-camera", daemon=True
            )
            self._thread.start()
            return self.status()

    def stop(self) -> CameraRuntimeStatus:
        thread: threading.Thread | None
        with self._lock:
            browser_active = self._source == "browser"
            self._state = "stopping" if self._thread and self._thread.is_alive() else "stopped"
            self._stop_event.set()
            thread = self._thread

        if thread and thread.is_alive():
            thread.join(timeout=self._stop_join_timeout_seconds)

        if thread and thread.is_alive():
            with self._lock:
                self._release_capture_locked()
            thread.join(timeout=self._stop_join_timeout_seconds)

        with self._lock:
            self._release_capture_locked()
            if thread and thread.is_alive():
                self._thread = thread
                self._state = "stop_timeout"
                self._last_error = "camera_stop_timeout"
            else:
                self._thread = None
                self._state = "stopped"
                self._source = None
                self._browser_started_at = None
                if browser_active:
                    self._latest_frame = None
                    self._backend_name = None
                    self._camera_fps = 0.0
            return self.status()

    def start_browser(self, config: CameraConfig) -> CameraRuntimeStatus:
        """Select browser frame ingestion as the active capacity-one camera source."""
        self.stop()
        with self._lock:
            self._config = config
            self._latest_frame = None
            self._captured_frame_count = 0
            self._capture_failures = 0
            self._camera_fps = 0.0
            self._consecutive_failures = 0
            self._last_error = None
            self._backend_name = "browser"
            self._source = "browser"
            self._browser_started_at = self._clock()
            self._state = "starting"
            self._stop_event.clear()
            return self.status()

    def stop_browser(self) -> CameraRuntimeStatus:
        with self._lock:
            browser_active = self._source == "browser"
        if not browser_active:
            return self.status()
        return self.stop()

    def ingest_browser_jpeg(self, payload: bytes) -> CameraRuntimeStatus:
        if cv2 is None:
            raise ValueError("opencv_unavailable")
        if not payload:
            raise ValueError("browser_frame_empty")
        encoded = np.frombuffer(payload, dtype=np.uint8)
        try:
            frame = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        except Exception as exc:  # pragma: no cover - native decoder failures vary by host
            raise ValueError("browser_frame_decode_failed") from exc
        if frame is None or not self._valid_frame(frame):
            raise ValueError("browser_frame_decode_failed")
        return self.ingest_browser_frame(frame)

    def ingest_browser_frame(self, frame: np.ndarray) -> CameraRuntimeStatus:
        if not self._valid_frame(frame):
            raise ValueError("browser_frame_invalid")

        timestamp = self._clock()
        height, width = frame.shape[:2]
        with self._lock:
            if self._source != "browser":
                raise RuntimeError("browser_camera_not_started")

            previous = self._latest_frame
            if previous is not None:
                elapsed = timestamp - previous.timestamp
                if elapsed > self._browser_frame_timeout_seconds:
                    self._camera_fps = 0.0
                elif elapsed > 0.0:
                    instantaneous_fps = min(240.0, 1.0 / elapsed)
                    self._camera_fps = (
                        instantaneous_fps
                        if self._camera_fps <= 0.0
                        else self._camera_fps * 0.8 + instantaneous_fps * 0.2
                    )

            sequence = self._captured_frame_count + 1
            self._latest_frame = FrameSnapshot(
                sequence=sequence,
                timestamp=timestamp,
                width=int(width),
                height=int(height),
                frame=frame.copy(),
            )
            self._captured_frame_count = sequence
            self._state = "running"
            self._last_error = None
            self._consecutive_failures = 0
            return self.status()

    def restart(self, config: CameraConfig | None = None) -> CameraRuntimeStatus:
        current = config or self._config
        self.stop()
        return self.start(current)

    def status(self) -> CameraRuntimeStatus:
        with self._lock:
            browser_stale = self._browser_frame_is_stale_locked()
            latest = None if browser_stale else self._latest_frame
            thread_alive = bool(self._thread and self._thread.is_alive())
            return CameraRuntimeStatus(
                state="disconnected" if browser_stale else self._state,
                selected_index=self._config.index,
                requested_width=self._config.width,
                requested_height=self._config.height,
                requested_fps=self._config.fps,
                captured_frame_count=self._captured_frame_count,
                camera_fps=self._camera_fps,
                capture_failures=self._capture_failures,
                latest_frame_timestamp=latest.timestamp if latest else None,
                latest_frame_width=latest.width if latest else None,
                latest_frame_height=latest.height if latest else None,
                backend_name=self._backend_name,
                last_error="browser_frame_stale" if browser_stale else self._last_error,
                thread_alive=thread_alive,
                buffered_frame_count=1 if latest is not None else 0,
                consecutive_failures=self._consecutive_failures,
            )

    def latest_frame(self) -> FrameSnapshot | None:
        with self._lock:
            if self._latest_frame is None or self._browser_frame_is_stale_locked():
                return None
            return self._latest_frame.copy()

    def _browser_frame_is_stale_locked(self) -> bool:
        if self._source != "browser":
            return False
        latest_timestamp = (
            self._latest_frame.timestamp
            if self._latest_frame is not None
            else self._browser_started_at
        )
        if latest_timestamp is None:
            return False
        return self._clock() - latest_timestamp > self._browser_frame_timeout_seconds

    def _capture_loop(self) -> None:
        fps_window_start = self._clock()
        fps_window_count = 0
        sequence = 0

        while not self._stop_event.is_set():
            with self._lock:
                capture_ref = self._capture
            if capture_ref is None:
                capture, backend_name, error = self._open_capture(
                    self._config.index,
                    self._config,
                )
                with self._lock:
                    self._capture = capture
                    self._backend_name = backend_name
                if capture is not None:
                    continue
                self._record_failure(error or "camera_open_failed")
                self._sleep(self._disconnect_backoff_seconds)
                continue

            try:
                ok, frame = capture_ref.read()
            except PermissionError:
                if self._stop_event.is_set():
                    break
                self._record_failure("camera_permission_denied")
                self._release_after_repeated_failure()
                self._sleep(self._disconnect_backoff_seconds)
                continue
            except Exception:
                if self._stop_event.is_set():
                    break
                logger.warning("camera_read_exception", exc_info=True)
                self._record_failure("camera_read_exception")
                self._release_after_repeated_failure()
                self._sleep(self._disconnect_backoff_seconds)
                continue
            if not ok or frame is None:
                if self._stop_event.is_set():
                    break
                self._record_failure("camera_read_failed")
                self._release_after_repeated_failure()
                self._sleep(self._disconnect_backoff_seconds)
                continue
            if not self._valid_frame(frame):
                if self._stop_event.is_set():
                    break
                self._record_failure("camera_empty_frame")
                self._release_after_repeated_failure()
                self._sleep(self._disconnect_backoff_seconds)
                continue

            timestamp = self._clock()
            height, width = frame.shape[:2]
            sequence += 1
            snapshot = FrameSnapshot(
                sequence=sequence,
                timestamp=timestamp,
                width=int(width),
                height=int(height),
                frame=frame.copy(),
            )

            fps_window_count += 1
            elapsed = timestamp - fps_window_start
            if elapsed >= 1.0:
                with self._lock:
                    self._camera_fps = fps_window_count / elapsed
                fps_window_start = timestamp
                fps_window_count = 0

            with self._lock:
                self._latest_frame = snapshot
                self._captured_frame_count += 1
                self._state = "running"
                self._last_error = None
                self._consecutive_failures = 0

        with self._lock:
            self._release_capture_locked()

    def _record_failure(self, error: str) -> None:
        with self._lock:
            self._state = "disconnected"
            self._last_error = error
            self._capture_failures += 1
            self._consecutive_failures += 1

    def _release_after_repeated_failure(self) -> None:
        with self._lock:
            if self._consecutive_failures >= self._release_after_failures:
                self._release_capture_locked()

    def _open_capture(
        self,
        index: int,
        config: CameraConfig,
    ) -> tuple[CaptureProtocol | None, str | None, str | None]:
        open_error = "camera_open_failed"
        for backend_name, backend_id in self._opencv_backends():
            capture: CaptureProtocol | None = None
            try:
                capture = self._capture_factory(index, backend_id)
                self._configure_capture(capture, config)
                if capture.isOpened():
                    return capture, backend_name, None
                capture.release()
            except PermissionError:
                open_error = "camera_permission_denied"
                logger.debug(
                    "camera_permission_denied index=%s backend=%s",
                    index,
                    backend_name,
                )
            except Exception as exc:  # pragma: no cover - defensive around native APIs
                logger.warning(
                    "camera_open_backend_failed index=%s backend=%s error=%s",
                    index,
                    backend_name,
                    exc,
                )
            finally:
                opened = False
                if capture is not None:
                    try:
                        opened = capture.isOpened()
                    except Exception:
                        opened = False
                if capture is not None and not opened:
                    try:
                        capture.release()
                    except Exception:
                        logger.debug("camera_failed_open_release_failed", exc_info=True)
        return None, None, open_error

    @staticmethod
    def _valid_frame(frame: np.ndarray) -> bool:
        return (
            isinstance(frame, np.ndarray)
            and frame.ndim >= 2
            and frame.shape[0] > 0
            and frame.shape[1] > 0
            and frame.size > 0
        )

    def _configure_capture(self, capture: CaptureProtocol, config: CameraConfig) -> None:
        if cv2 is None:
            return
        safe_sets = [
            (cv2.CAP_PROP_BUFFERSIZE, 1),
            (cv2.CAP_PROP_FRAME_WIDTH, config.width),
            (cv2.CAP_PROP_FRAME_HEIGHT, config.height),
            (cv2.CAP_PROP_FPS, config.fps),
        ]
        for prop_id, value in safe_sets:
            if value is None:
                continue
            try:
                capture.set(prop_id, float(value))
            except Exception:
                logger.debug("camera_property_set_failed prop_id=%s", prop_id, exc_info=True)

    def _release_capture_locked(self) -> None:
        if self._capture is not None:
            try:
                self._capture.release()
            except Exception:
                logger.warning("camera_release_failed", exc_info=True)
            finally:
                self._capture = None

    @staticmethod
    def _opencv_backends() -> list[tuple[str, int]]:
        if cv2 is None:
            return [("default", 0)]

        system = platform.system().lower()
        if system == "windows":
            return [
                ("dshow", int(getattr(cv2, "CAP_DSHOW", 0))),
                ("msmf", int(getattr(cv2, "CAP_MSMF", 0))),
                ("any", int(getattr(cv2, "CAP_ANY", 0))),
            ]
        if system == "darwin":
            return [
                ("avfoundation", int(getattr(cv2, "CAP_AVFOUNDATION", 0))),
                ("any", int(getattr(cv2, "CAP_ANY", 0))),
            ]
        return [
            ("v4l2", int(getattr(cv2, "CAP_V4L2", 0))),
            ("any", int(getattr(cv2, "CAP_ANY", 0))),
        ]

    @staticmethod
    def _default_capture_factory(index: int, backend_id: int) -> CaptureProtocol:
        if cv2 is None:
            raise RuntimeError("OpenCV is not available")
        return cv2.VideoCapture(index, backend_id)
