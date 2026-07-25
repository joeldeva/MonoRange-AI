from __future__ import annotations

import time

import numpy as np

from app.detection import (
    DetectionResult,
    FaceDetection,
    FaceDetector,
    FaceSelectionMode,
    FaceTrackManager,
    sanitize_face_detection,
)
from app.processing import FaceProcessingService


class StaticFrameCamera:
    def __init__(self) -> None:
        self.sequence = 0

    def latest_frame(self):
        from app.camera import FrameSnapshot

        self.sequence += 1
        return FrameSnapshot(
            sequence=self.sequence,
            timestamp=time.monotonic(),
            width=100,
            height=100,
            frame=np.zeros((100, 100, 3), dtype=np.uint8),
        )

    def status(self):
        from app.camera import CameraRuntimeStatus

        return CameraRuntimeStatus(
            state="running",
            selected_index=0,
            requested_width=100,
            requested_height=100,
            requested_fps=30,
            captured_frame_count=self.sequence,
            camera_fps=30,
            capture_failures=0,
            latest_frame_timestamp=time.monotonic(),
            latest_frame_width=100,
            latest_frame_height=100,
            backend_name="mock",
            last_error=None,
            thread_alive=True,
        )


class FakeDetector(FaceDetector):
    def __init__(self, faces: tuple[FaceDetection, ...]) -> None:
        self.faces = faces
        self.calls = 0

    def detect(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> DetectionResult:
        self.calls += 1
        frame_timestamp = timestamp if timestamp is not None else time.monotonic()
        return DetectionResult(
            timestamp=frame_timestamp,
            frame_width=frame_bgr.shape[1],
            frame_height=frame_bgr.shape[0],
            faces=self.faces,
            selected_face=self.faces[0] if self.faces else None,
            inference_time_ms=2.5,
        )


def make_face(
    *,
    x: float,
    y: float,
    width: float,
    height: float,
    confidence: float,
    frame_width: int = 100,
    frame_height: int = 100,
) -> FaceDetection:
    face = sanitize_face_detection(
        x=x,
        y=y,
        width=width,
        height=height,
        confidence=confidence,
        timestamp=1.0,
        frame_width=frame_width,
        frame_height=frame_height,
    )
    assert face is not None
    return face


def test_sanitize_rejects_invalid_boxes_and_clamps_valid_boxes() -> None:
    assert (
        sanitize_face_detection(
            x=10,
            y=10,
            width=0,
            height=10,
            confidence=0.9,
            timestamp=1.0,
            frame_width=100,
            frame_height=100,
        )
        is None
    )
    assert (
        sanitize_face_detection(
            x=200,
            y=10,
            width=20,
            height=20,
            confidence=0.9,
            timestamp=1.0,
            frame_width=100,
            frame_height=100,
        )
        is None
    )

    clamped = sanitize_face_detection(
        x=-10,
        y=90,
        width=30,
        height=30,
        confidence=2.0,
        timestamp=1.0,
        frame_width=100,
        frame_height=100,
    )

    assert clamped is not None
    assert clamped.x == 0
    assert clamped.y == 90
    assert clamped.width == 20
    assert clamped.height == 10
    assert clamped.confidence == 1.0


def test_selection_modes_handle_zero_one_and_multiple_faces() -> None:
    manager = FaceTrackManager()
    small_confident = make_face(x=0, y=0, width=10, height=10, confidence=0.99)
    large = make_face(x=60, y=60, width=30, height=30, confidence=0.8)
    centered = make_face(x=45, y=45, width=10, height=10, confidence=0.5)
    faces = (small_confident, large, centered)

    assert manager.select((), FaceSelectionMode.largest, 100, 100) is None
    assert manager.select((large,), FaceSelectionMode.largest, 100, 100) == large
    assert manager.select(faces, FaceSelectionMode.largest, 100, 100) == large
    assert manager.select(faces, FaceSelectionMode.highest_confidence, 100, 100) == small_confident
    assert manager.select(faces, FaceSelectionMode.nearest_to_centre, 100, 100) == centered


def test_persistent_tracking_keeps_continuity_for_nearby_face() -> None:
    manager = FaceTrackManager()
    first = make_face(x=20, y=20, width=20, height=20, confidence=0.9)
    tracked = manager.select((first,), FaceSelectionMode.persistent_track, 100, 100)
    assert tracked is not None

    nearby = make_face(x=22, y=22, width=20, height=20, confidence=0.6)
    distractor = make_face(x=70, y=70, width=25, height=25, confidence=0.99)
    selected = manager.select((nearby, distractor), FaceSelectionMode.persistent_track, 100, 100)

    assert selected is not None
    assert selected.x == nearby.x
    assert selected.track_id == tracked.track_id


def test_processing_service_accepts_replaceable_fake_detector() -> None:
    face = make_face(x=10, y=10, width=20, height=20, confidence=0.8)
    detector = FakeDetector((face,))
    service = FaceProcessingService(
        camera_manager=StaticFrameCamera(),
        detector=detector,
        idle_sleep_seconds=0.001,
    )

    service.start()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and service.status().processed_frame_count == 0:
        time.sleep(0.01)
    status = service.status()
    service.stop()

    assert detector.calls > 0
    assert status.processed_frame_count > 0
    assert status.metrics.detected_faces == 1
    assert status.metrics.success_rate == 1.0
    assert status.latest_result is not None
    assert len(status.latest_result.faces) == 1


def test_processing_service_handles_missing_detections_normally() -> None:
    service = FaceProcessingService(
        camera_manager=StaticFrameCamera(),
        detector=FakeDetector(()),
        idle_sleep_seconds=0.001,
    )

    service.start()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and service.status().processed_frame_count == 0:
        time.sleep(0.01)
    status = service.status()
    service.stop()

    assert status.last_error is None
    assert status.metrics.detected_faces == 0
    assert status.metrics.success_rate == 0.0
    assert status.latest_result is not None
    assert status.latest_result.selected_face is None
