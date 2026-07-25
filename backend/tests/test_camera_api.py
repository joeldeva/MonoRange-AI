from __future__ import annotations

from fastapi.testclient import TestClient

from app.camera import CameraConfig, CameraProbeResult, CameraRuntimeStatus
from app.detection import DetectionResult, DetectorMetrics, sanitize_face_detection
from app.main import app
from app.processing import ProcessingStatus


class FakeCameraManager:
    def __init__(self) -> None:
        self.started = False
        self.config = CameraConfig()
        self.stop_count = 0
        self.browser_payload: bytes | None = None

    def list_cameras(self) -> list[CameraProbeResult]:
        return [
            CameraProbeResult(index=0, available=False, backend_name=None),
            CameraProbeResult(index=1, available=True, backend_name="mock"),
        ]

    def start(self, config: CameraConfig) -> CameraRuntimeStatus:
        self.started = True
        self.config = config
        return self.status()

    def stop(self) -> CameraRuntimeStatus:
        self.started = False
        self.stop_count += 1
        return self.status()

    def start_browser(self, config: CameraConfig) -> CameraRuntimeStatus:
        self.started = True
        self.config = config
        return self.status()

    def ingest_browser_jpeg(self, payload: bytes) -> CameraRuntimeStatus:
        if not self.started:
            raise RuntimeError("browser_camera_not_started")
        self.browser_payload = payload
        return self.status()

    def stop_browser(self) -> CameraRuntimeStatus:
        return self.stop()

    def restart(self, config: CameraConfig | None = None) -> CameraRuntimeStatus:
        self.stop()
        self.start(config or self.config)
        return self.status()

    def status(self) -> CameraRuntimeStatus:
        return CameraRuntimeStatus(
            state="running" if self.started else "stopped",
            selected_index=self.config.index,
            requested_width=self.config.width,
            requested_height=self.config.height,
            requested_fps=self.config.fps,
            captured_frame_count=7 if self.started else 0,
            camera_fps=30.0 if self.started else 0.0,
            capture_failures=0,
            latest_frame_timestamp=123.0 if self.started else None,
            latest_frame_width=self.config.width,
            latest_frame_height=self.config.height,
            backend_name="mock" if self.started else None,
            last_error=None,
            thread_alive=self.started,
        )


def test_camera_api_routes(monkeypatch) -> None:
    fake_manager = FakeCameraManager()
    monkeypatch.setattr("app.main.camera_manager", fake_manager)

    with TestClient(app) as client:
        cameras = client.get("/api/cameras")
        start = client.post(
            "/api/camera/start",
            json={"index": 1, "width": 640, "height": 480, "fps": 30},
        )
        status = client.get("/api/camera/status")
        restart = client.post(
            "/api/camera/restart",
            json={"index": 1, "width": 320, "height": 240, "fps": 15},
        )
        stop = client.post("/api/camera/stop")

    assert cameras.status_code == 200
    assert cameras.json()["cameras"][1]["available"] is True
    assert start.status_code == 200
    assert start.json()["state"] == "running"
    assert start.json()["requested_width"] == 640
    assert status.json()["captured_frame_count"] == 7
    assert restart.json()["requested_width"] == 320
    assert stop.json()["state"] == "stopped"


def test_detector_status_route_uses_processing_service(monkeypatch) -> None:
    face = sanitize_face_detection(
        x=1,
        y=2,
        width=10,
        height=12,
        confidence=0.75,
        timestamp=123.0,
        frame_width=100,
        frame_height=80,
    )
    assert face is not None

    class FakeProcessingService:
        def start(self) -> None:
            return

        def stop(self) -> None:
            return

        def status(self) -> ProcessingStatus:
            result = DetectionResult(
                timestamp=123.0,
                frame_width=100,
                frame_height=80,
                faces=(face,),
                selected_face=face,
                inference_time_ms=3.0,
            )
            return ProcessingStatus(
                state="running",
                camera_state="running",
                detector_loaded=True,
                last_error=None,
                processed_frame_count=5,
                last_frame_sequence=5,
                metrics=DetectorMetrics(
                    inference_time_ms=3.0,
                    detector_fps=20.0,
                    success_rate=1.0,
                    detected_faces=1,
                    processed_frames=5,
                    successful_frames=5,
                ),
                latest_result=result,
            )

    monkeypatch.setattr("app.main.processing_service", FakeProcessingService())

    with TestClient(app) as client:
        response = client.get("/api/detector/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["detector_loaded"] is True
    assert payload["metrics"]["detected_faces"] == 1
    assert payload["faces"][0]["width"] == 10
    assert payload["selected_face"]["confidence"] == 0.75


def test_browser_camera_api_routes(monkeypatch) -> None:
    fake_manager = FakeCameraManager()
    monkeypatch.setattr("app.main.camera_manager", fake_manager)

    with TestClient(app) as client:
        started = client.post(
            "/api/camera/browser/start",
            json={"width": 640, "height": 480, "fps": 10},
        )
        uploaded = client.post(
            "/api/camera/browser/frame",
            content=b"jpeg-payload",
            headers={"Content-Type": "image/jpeg"},
        )
        stopped = client.post("/api/camera/browser/stop")

    assert started.status_code == 200
    assert started.json()["selected_index"] == -1
    assert uploaded.status_code == 204
    assert fake_manager.browser_payload == b"jpeg-payload"
    assert stopped.status_code == 200
    assert stopped.json()["state"] == "stopped"


def test_browser_camera_frame_rejects_wrong_media_type(monkeypatch) -> None:
    fake_manager = FakeCameraManager()
    monkeypatch.setattr("app.main.camera_manager", fake_manager)

    with TestClient(app) as client:
        response = client.post(
            "/api/camera/browser/frame",
            content=b"not-an-image",
            headers={"Content-Type": "application/octet-stream"},
        )

    assert response.status_code == 415
    assert response.json()["detail"]["code"] == "browser_frame_media_type_invalid"
