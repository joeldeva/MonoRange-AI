from __future__ import annotations

import threading
import time
from collections.abc import Callable

import cv2
import numpy as np

from app.camera import CameraConfig, CameraManager, CameraProbeResult


class MockCapture:
    def __init__(
        self,
        *,
        opened: bool = True,
        fail_after: int | None = None,
        frame_shape: tuple[int, int, int] = (3, 4, 3),
        read_delay_seconds: float = 0.001,
    ) -> None:
        self.opened = opened
        self.fail_after = fail_after
        self.frame_shape = frame_shape
        self.read_delay_seconds = read_delay_seconds
        self.read_count = 0
        self.released = False
        self.properties: dict[int, float] = {}

    def isOpened(self) -> bool:
        return self.opened and not self.released

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self.read_delay_seconds > 0:
            time.sleep(self.read_delay_seconds)
        if self.fail_after is not None and self.read_count >= self.fail_after:
            return False, None
        self.read_count += 1
        frame = np.full(self.frame_shape, self.read_count % 256, dtype=np.uint8)
        return True, frame

    def release(self) -> None:
        self.released = True
        self.opened = False

    def set(self, prop_id: int, value: float) -> bool:
        self.properties[prop_id] = value
        return True

    def get(self, prop_id: int) -> float:
        return self.properties.get(prop_id, 0.0)


def wait_until(predicate: Callable[[], bool], timeout_seconds: float = 2.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition was not met before timeout")


def test_repeated_start_and_stop_are_safe() -> None:
    captures: list[MockCapture] = []

    def factory(index: int, backend_id: int) -> MockCapture:
        capture = MockCapture()
        captures.append(capture)
        return capture

    manager = CameraManager(capture_factory=factory)
    manager.start(CameraConfig(index=0, width=640, height=480, fps=30))
    manager.start(CameraConfig(index=0, width=640, height=480, fps=30))
    wait_until(lambda: manager.status().captured_frame_count > 0)

    first_stop = manager.stop()
    second_stop = manager.stop()

    assert first_stop.state == "stopped"
    assert second_stop.state == "stopped"
    assert captures[-1].released is True


def test_only_latest_frame_is_retained_and_returned_as_copy() -> None:
    manager = CameraManager(capture_factory=lambda index, backend_id: MockCapture())
    manager.start(CameraConfig(index=0))
    wait_until(lambda: manager.status().captured_frame_count >= 5)

    snapshot = manager.latest_frame()
    assert snapshot is not None
    captured_value = int(snapshot.frame[0, 0, 0])
    snapshot.frame[:, :, :] = 0

    next_snapshot = manager.latest_frame()
    manager.stop()

    assert next_snapshot is not None
    assert next_snapshot.sequence >= snapshot.sequence
    assert int(next_snapshot.frame[0, 0, 0]) >= captured_value
    assert int(next_snapshot.frame[0, 0, 0]) != 0


def test_camera_failure_produces_structured_state_and_backoff() -> None:
    sleep_calls: list[float] = []

    def sleep_fn(seconds: float) -> None:
        sleep_calls.append(seconds)
        time.sleep(0.001)

    manager = CameraManager(
        capture_factory=lambda index, backend_id: MockCapture(fail_after=0),
        sleep_fn=sleep_fn,
        disconnect_backoff_seconds=0.05,
    )
    manager.start(CameraConfig(index=0))
    wait_until(lambda: manager.status().capture_failures >= 2)

    status = manager.status()
    manager.stop()

    assert status.state == "disconnected"
    assert status.last_error == "camera_read_failed"
    assert status.capture_failures >= 2
    assert sleep_calls
    assert all(call == 0.05 for call in sleep_calls)


def test_list_cameras_uses_mocked_capture_without_physical_camera() -> None:
    def factory(index: int, backend_id: int) -> MockCapture:
        return MockCapture(opened=index == 1)

    manager = CameraManager(capture_factory=factory, max_probe_index=2)
    cameras = manager.list_cameras()

    assert [camera.index for camera in cameras] == [0, 1, 2]
    assert [camera.available for camera in cameras] == [False, True, False]


def test_list_cameras_does_not_probe_devices_during_active_capture() -> None:
    captures: list[MockCapture] = []

    def factory(index: int, backend_id: int) -> MockCapture:
        capture = MockCapture()
        captures.append(capture)
        return capture

    manager = CameraManager(capture_factory=factory, max_probe_index=2)
    manager.start(CameraConfig(index=1))
    wait_until(lambda: manager.status().captured_frame_count > 0)
    capture_count = len(captures)

    cameras = manager.list_cameras()
    manager.stop()

    assert len(captures) == capture_count
    assert cameras == [
        CameraProbeResult(index=1, available=True, backend_name=manager.status().backend_name)
    ]


def test_no_camera_remains_structured_and_stops_cleanly() -> None:
    captures: list[MockCapture] = []

    def factory(index: int, backend_id: int) -> MockCapture:
        capture = MockCapture(opened=False)
        captures.append(capture)
        return capture

    manager = CameraManager(
        capture_factory=factory,
        disconnect_backoff_seconds=0.01,
    )
    manager.start(CameraConfig(index=0))
    wait_until(lambda: manager.status().last_error == "camera_open_failed")

    status = manager.status()
    stopped = manager.stop()

    assert status.state == "disconnected"
    assert status.buffered_frame_count == 0
    assert status.thread_alive is True
    assert stopped.state == "stopped"
    assert stopped.thread_alive is False
    assert captures and all(capture.released for capture in captures)


def test_permission_denial_is_reported_without_thread_crash() -> None:
    sleep_calls: list[float] = []

    def denied_factory(index: int, backend_id: int) -> MockCapture:
        raise PermissionError("camera access denied")

    def backoff(seconds: float) -> None:
        sleep_calls.append(seconds)
        time.sleep(0.001)

    manager = CameraManager(
        capture_factory=denied_factory,
        sleep_fn=backoff,
        disconnect_backoff_seconds=0.02,
    )
    manager.start(CameraConfig(index=0))
    wait_until(lambda: manager.status().last_error == "camera_permission_denied")
    status = manager.status()
    manager.stop()

    assert status.state == "disconnected"
    assert status.thread_alive is True
    assert status.capture_failures >= 1
    assert sleep_calls and all(value == 0.02 for value in sleep_calls)


def test_empty_frames_are_rejected_and_failed_capture_is_released() -> None:
    captures: list[MockCapture] = []

    def factory(index: int, backend_id: int) -> MockCapture:
        capture = MockCapture(frame_shape=(0, 0, 3), read_delay_seconds=0.001)
        captures.append(capture)
        return capture

    manager = CameraManager(
        capture_factory=factory,
        disconnect_backoff_seconds=0.01,
        release_after_failures=2,
    )
    manager.start(CameraConfig(index=0))
    wait_until(lambda: manager.status().capture_failures >= 2)
    status = manager.status()
    manager.stop()

    assert status.last_error == "camera_empty_frame"
    assert status.buffered_frame_count == 0
    assert captures[0].released is True


def test_capture_read_exception_isolated_and_released() -> None:
    class RaisingCapture(MockCapture):
        def read(self) -> tuple[bool, np.ndarray | None]:
            raise RuntimeError("native read failure")

    captures: list[RaisingCapture] = []

    def factory(index: int, backend_id: int) -> RaisingCapture:
        capture = RaisingCapture()
        captures.append(capture)
        return capture

    manager = CameraManager(
        capture_factory=factory,
        disconnect_backoff_seconds=0.01,
        release_after_failures=1,
    )
    manager.start(CameraConfig(index=0))
    wait_until(lambda: manager.status().last_error == "camera_read_exception")
    manager.stop()

    assert captures[0].released is True


def test_camera_disconnection_after_valid_frames_releases_capture() -> None:
    first_capture = MockCapture(fail_after=2, read_delay_seconds=0.001)
    open_attempt = 0

    def factory(index: int, backend_id: int) -> MockCapture:
        nonlocal open_attempt
        open_attempt += 1
        if open_attempt == 1:
            return first_capture
        return MockCapture(opened=False)

    manager = CameraManager(
        capture_factory=factory,
        disconnect_backoff_seconds=0.01,
        release_after_failures=2,
    )
    manager.start(CameraConfig(index=0))
    wait_until(lambda: first_capture.released)
    status = manager.status()
    manager.stop()

    assert status.captured_frame_count == 2
    assert status.state == "disconnected"
    assert status.last_error in {"camera_read_failed", "camera_open_failed"}
    assert status.buffered_frame_count == 1


def test_stop_releases_capture_to_unblock_native_read() -> None:
    class BlockingCapture(MockCapture):
        def __init__(self) -> None:
            super().__init__()
            self.read_started = threading.Event()
            self.release_requested = threading.Event()

        def read(self) -> tuple[bool, np.ndarray | None]:
            self.read_started.set()
            self.release_requested.wait(timeout=1.0)
            return False, None

        def release(self) -> None:
            super().release()
            self.release_requested.set()

    capture = BlockingCapture()
    manager = CameraManager(
        capture_factory=lambda index, backend_id: capture,
        stop_join_timeout_seconds=0.05,
    )
    manager.start(CameraConfig(index=0))
    assert capture.read_started.wait(timeout=1.0)

    stopped = manager.stop()

    assert capture.released is True
    assert stopped.state == "stopped"
    assert stopped.thread_alive is False


def test_accelerated_ten_minute_frame_count_keeps_capacity_one() -> None:
    capture = MockCapture(frame_shape=(2, 2, 3), read_delay_seconds=0.0)
    manager = CameraManager(capture_factory=lambda index, backend_id: capture)
    manager.start(CameraConfig(index=0, fps=30))
    wait_until(
        lambda: manager.status().captured_frame_count >= 18_000,
        timeout_seconds=5.0,
    )

    stopped = manager.stop()
    snapshot = manager.latest_frame()

    assert stopped.buffered_frame_count == 1
    assert snapshot is not None
    assert snapshot.sequence == stopped.captured_frame_count
    assert capture.released is True


def test_browser_camera_keeps_only_latest_frame_and_stops_safely() -> None:
    manager = CameraManager()
    manager.start_browser(CameraConfig(index=-1, width=640, height=480, fps=10))

    first = np.full((3, 4, 3), 10, dtype=np.uint8)
    second = np.full((3, 4, 3), 20, dtype=np.uint8)
    manager.ingest_browser_frame(first)
    manager.ingest_browser_frame(second)

    status = manager.status()
    snapshot = manager.latest_frame()
    first_stop = manager.stop_browser()
    second_stop = manager.stop_browser()

    assert status.state == "running"
    assert status.backend_name == "browser"
    assert status.captured_frame_count == 2
    assert status.buffered_frame_count == 1
    assert snapshot is not None
    assert snapshot.sequence == 2
    assert np.all(snapshot.frame == 20)
    assert first_stop.state == "stopped"
    assert first_stop.buffered_frame_count == 0
    assert second_stop.state == "stopped"


def test_browser_camera_expires_stale_frames_and_recovers() -> None:
    now = 100.0

    def clock() -> float:
        return now

    manager = CameraManager(clock_fn=clock, browser_frame_timeout_seconds=1.0)
    manager.start_browser(CameraConfig(index=-1))
    manager.ingest_browser_frame(np.ones((2, 2, 3), dtype=np.uint8))

    now += 1.1
    stale_status = manager.status()

    assert stale_status.state == "disconnected"
    assert stale_status.last_error == "browser_frame_stale"
    assert stale_status.buffered_frame_count == 0
    assert manager.latest_frame() is None

    manager.ingest_browser_frame(np.full((2, 2, 3), 2, dtype=np.uint8))
    recovered = manager.status()
    manager.stop_browser()

    assert recovered.state == "running"
    assert recovered.last_error is None


def test_browser_camera_rejects_frames_before_start() -> None:
    manager = CameraManager()

    try:
        manager.ingest_browser_frame(np.ones((2, 2, 3), dtype=np.uint8))
    except RuntimeError as exc:
        assert str(exc) == "browser_camera_not_started"
    else:
        raise AssertionError("browser frame was accepted before browser camera start")


def test_browser_camera_decodes_jpeg_payload() -> None:
    manager = CameraManager()
    manager.start_browser(CameraConfig(index=-1))
    source = np.full((6, 8, 3), 120, dtype=np.uint8)
    encoded, payload = cv2.imencode(".jpg", source)
    assert encoded is True

    status = manager.ingest_browser_jpeg(payload.tobytes())
    snapshot = manager.latest_frame()
    manager.stop_browser()

    assert status.state == "running"
    assert status.latest_frame_width == 8
    assert status.latest_frame_height == 6
    assert snapshot is not None
    assert snapshot.frame.shape == source.shape
