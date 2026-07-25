import asyncio
import time

import numpy as np
from fastapi.testclient import TestClient

from app.camera import CameraRuntimeStatus, FrameSnapshot
from app.detection import DetectionResult, DetectorMetrics, sanitize_face_detection
from app.main import _fresh_selected_face, _mjpeg_frame_generator, app, benchmark_service
from app.processing import ProcessingStatus


class DisconnectAfterFirstFrameRequest:
    def __init__(self) -> None:
        self.calls = 0

    async def is_disconnected(self) -> bool:
        self.calls += 1
        return self.calls > 1


class NeverDisconnectRequest:
    async def is_disconnected(self) -> bool:
        return False


def test_runtime_settings_round_trip() -> None:
    with TestClient(app) as client:
        response = client.get("/api/settings")
        assert response.status_code == 200
        original = response.json()

        patched = client.patch(
            "/api/settings",
            json={
                "active_mode": "Fast",
                "jpeg_quality": 72,
                "metrics_update_hz": 5,
                "mjpeg_max_fps": 12,
            },
        )
        assert patched.status_code == 200
        payload = patched.json()
        assert payload["active_mode"] == "Fast"
        assert payload["jpeg_quality"] == 72
        assert payload["metrics_update_hz"] == 5
        assert payload["mjpeg_max_fps"] == 12

        client.patch("/api/settings", json=original)


def test_invalid_runtime_mode_is_rejected() -> None:
    with TestClient(app) as client:
        response = client.patch("/api/settings", json={"active_mode": "Turbo"})

    assert response.status_code == 400


def test_adaptive_scheduler_can_be_bypassed_immediately() -> None:
    with TestClient(app) as client:
        original = client.get("/api/settings").json()
        adaptive = client.patch("/api/settings", json={"active_mode": "Adaptive"})
        fixed = client.patch("/api/settings", json={"active_mode": "Fast"})
        client.patch("/api/settings", json=original)

    assert adaptive.status_code == 200
    assert adaptive.json()["scheduler"]["enabled"] is True
    assert fixed.status_code == 200
    assert fixed.json()["scheduler"]["enabled"] is False
    assert fixed.json()["scheduler"]["last_decision"] == "fixed_mode_applied"


def test_current_metrics_snapshot_contains_required_sections() -> None:
    with TestClient(app) as client:
        response = client.get("/api/metrics/current")

    assert response.status_code == 200
    payload = response.json()
    assert "camera_status" in payload
    assert "measurement" in payload
    assert "system" in payload
    assert "warnings" in payload
    assert "frame_quality" in payload
    assert payload["active_mode"] in {"Fast", "Balanced", "Accurate", "Adaptive"}


def test_websocket_metrics_returns_structured_snapshot() -> None:
    with TestClient(app) as client:
        with client.websocket_connect("/ws/metrics") as websocket:
            payload = websocket.receive_json()
        health = client.get("/api/health")

    assert "camera_status" in payload
    assert "measurement" in payload
    assert "timestamp" in payload
    assert health.status_code == 200


def test_legacy_websocket_path_remains_compatible() -> None:
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as websocket:
            payload = websocket.receive_json()

    assert "camera_status" in payload
    assert "measurement" in payload


def test_backend_lifespan_can_restart_cleanly() -> None:
    for _ in range(2):
        with TestClient(app) as client:
            assert client.get("/api/health").status_code == 200


async def test_mjpeg_generator_yields_frame_and_closes_cleanly() -> None:
    generator = _mjpeg_frame_generator(DisconnectAfterFirstFrameRequest())
    try:
        first_chunk = await generator.__anext__()
        assert b"--frame" in first_chunk
        assert b"Content-Type: image/jpeg" in first_chunk
    finally:
        await generator.aclose()


def test_backend_still_responds_after_stream_generator_disconnect() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")

    assert health.status_code == 200
    assert health.json()["ok"] is True


def test_snapshot_export_requires_a_real_camera_frame(monkeypatch) -> None:
    class EmptyCamera:
        def latest_frame(self) -> None:
            return None

    with TestClient(app) as client:
        with monkeypatch.context() as context:
            context.setattr("app.main.camera_manager", EmptyCamera())
            response = client.get("/api/snapshot.jpg")

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "snapshot_unavailable",
        "reason": "no_camera_frame",
    }


def test_snapshot_export_returns_annotated_jpeg(monkeypatch) -> None:
    class SnapshotCamera:
        def latest_frame(self) -> FrameSnapshot:
            return FrameSnapshot(
                sequence=1,
                timestamp=time.monotonic(),
                width=64,
                height=48,
                frame=np.zeros((48, 64, 3), dtype=np.uint8),
            )

        def status(self) -> CameraRuntimeStatus:
            return CameraRuntimeStatus(
                state="running",
                selected_index=0,
                requested_width=64,
                requested_height=48,
                requested_fps=30,
                captured_frame_count=1,
                camera_fps=30,
                capture_failures=0,
                latest_frame_timestamp=time.monotonic(),
                latest_frame_width=64,
                latest_frame_height=48,
                backend_name="mock",
                last_error=None,
                thread_alive=True,
            )

    with TestClient(app) as client:
        with monkeypatch.context() as context:
            context.setattr("app.main.camera_manager", SnapshotCamera())
            response = client.get("/api/snapshot.jpg")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-monorange-timestamp"]
    assert response.content.startswith(b"\xff\xd8")


def test_benchmark_api_rejects_overlapping_runs(monkeypatch) -> None:
    request = {
        "ground_truth_distance_m": 1.5,
        "ground_truth_lateral_offset_m": 0.25,
        "lighting_label": "normal",
        "pose_label": "front",
        "selected_mode": "Balanced",
        "duration_seconds": 5,
        "notes": "overlap test",
    }
    with monkeypatch.context() as context:
        context.setattr(benchmark_service, "_try_persist_session", lambda _: None)
        with TestClient(app) as client:
            first = client.post("/api/benchmark/start", json=request)
            second = client.post("/api/benchmark/start", json=request)
            stopped = client.post("/api/benchmark/stop")
            client.post("/api/benchmark/reset")

    assert first.status_code == 200
    assert second.status_code == 409
    assert stopped.status_code == 200


def test_idle_benchmark_has_no_placeholder_measurements() -> None:
    with TestClient(app) as client:
        client.post("/api/benchmark/reset")
        payload = client.get("/api/benchmark/session").json()

    assert payload["state"] == "idle"
    assert payload["test_case"] is None
    assert payload["summary"]["test_case"] is None
    assert payload["summary"]["mean_absolute_distance_error_m"] is None
    assert payload["summary"]["average_fps"] is None
    assert payload["summary"]["detection_success_rate"] is None


def test_missing_model_and_multiple_faces_publish_structured_warnings(monkeypatch) -> None:
    face_a = sanitize_face_detection(
        x=100,
        y=100,
        width=100,
        height=120,
        confidence=0.9,
        timestamp=time.monotonic(),
        frame_width=640,
        frame_height=480,
    )
    face_b = sanitize_face_detection(
        x=350,
        y=100,
        width=90,
        height=110,
        confidence=0.8,
        timestamp=time.monotonic(),
        frame_width=640,
        frame_height=480,
    )
    assert face_a is not None and face_b is not None

    class FakeProcessingService:
        def __init__(self, *, loaded: bool, faces=()) -> None:
            self.loaded = loaded
            self.faces = faces

        def status(self) -> ProcessingStatus:
            result = (
                None
                if not self.faces
                else DetectionResult(
                    timestamp=time.monotonic(),
                    frame_width=640,
                    frame_height=480,
                    faces=self.faces,
                    selected_face=self.faces[0],
                    inference_time_ms=1.0,
                )
            )
            return ProcessingStatus(
                state="running",
                camera_state="stopped",
                detector_loaded=self.loaded,
                last_error=None,
                processed_frame_count=1,
                last_frame_sequence=1,
                metrics=DetectorMetrics(),
                latest_result=result,
            )

    with TestClient(app) as client:
        with monkeypatch.context() as context:
            context.setattr(
                "app.main.processing_service",
                FakeProcessingService(loaded=False),
            )
            missing = client.get("/api/metrics/current").json()
        with monkeypatch.context() as context:
            context.setattr(
                "app.main.processing_service",
                FakeProcessingService(loaded=True, faces=(face_a, face_b)),
            )
            multiple = client.get("/api/metrics/current").json()

    assert missing["face_status"] == "stopped"
    assert "face_detector_model_missing" in missing["warnings"]
    assert multiple["face_count"] == 2
    assert "multiple_faces" in multiple["warnings"]


def test_stale_selected_face_is_not_republished() -> None:
    face = sanitize_face_detection(
        x=100,
        y=100,
        width=100,
        height=120,
        confidence=0.9,
        timestamp=time.monotonic() - 10.0,
        frame_width=640,
        frame_height=480,
    )
    assert face is not None
    stale = DetectionResult(
        timestamp=time.monotonic() - 10.0,
        frame_width=640,
        frame_height=480,
        faces=(face,),
        selected_face=face,
        inference_time_ms=1.0,
    )

    assert _fresh_selected_face(stale) is None


async def test_slow_mjpeg_consumer_does_not_create_background_queue(monkeypatch) -> None:
    class CountingCamera:
        def __init__(self) -> None:
            self.latest_calls = 0

        def latest_frame(self) -> FrameSnapshot:
            self.latest_calls += 1
            return FrameSnapshot(
                sequence=self.latest_calls,
                timestamp=time.monotonic(),
                width=8,
                height=8,
                frame=np.zeros((8, 8, 3), dtype=np.uint8),
            )

        def status(self) -> CameraRuntimeStatus:
            return CameraRuntimeStatus(
                state="running",
                selected_index=0,
                requested_width=8,
                requested_height=8,
                requested_fps=30,
                captured_frame_count=self.latest_calls,
                camera_fps=30,
                capture_failures=0,
                latest_frame_timestamp=time.monotonic(),
                latest_frame_width=8,
                latest_frame_height=8,
                backend_name="mock",
                last_error=None,
                thread_alive=True,
            )

    camera = CountingCamera()
    with monkeypatch.context() as context:
        context.setattr("app.main.camera_manager", camera)
        generator = _mjpeg_frame_generator(NeverDisconnectRequest())
        try:
            await generator.__anext__()
            calls_after_pull = camera.latest_calls
            await asyncio.sleep(0.05)
            assert camera.latest_calls == calls_after_pull
        finally:
            await generator.aclose()


def test_benchmark_export_failure_is_structured_and_server_survives(monkeypatch) -> None:
    def fail_export() -> str:
        raise OSError("simulated export failure")

    with TestClient(app) as client:
        with monkeypatch.context() as context:
            context.setattr(benchmark_service, "export_json", fail_export)
            failed = client.get("/api/benchmark/export.json")
        health = client.get("/api/health")

    assert failed.status_code == 503
    assert failed.json()["detail"] == {
        "code": "benchmark_export_failed",
        "format": "json",
    }
    assert health.status_code == 200
