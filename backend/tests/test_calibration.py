from __future__ import annotations

import json
import math
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.calibration import (
    CalibrationManager,
    CalibrationProfileStore,
    CalibrationProfileType,
    CalibrationSampleRejectionReason,
    CalibrationSessionConfig,
    CameraResolution,
    PrincipalPoint,
)
from app.detection import DetectionResult, FaceDetection
from app.main import app

_TIMESTAMP = 1000.0


def make_face(
    *,
    width: float = 100.0,
    confidence: float = 0.9,
    x: float = 270.0,
    y: float = 120.0,
    frame_width: int = 640,
    frame_height: int = 480,
    yaw_rad: float | None = None,
) -> FaceDetection:
    return FaceDetection(
        x=x,
        y=y,
        width=width,
        height=140.0,
        center_x=x + width / 2.0,
        center_y=y + 70.0,
        confidence=confidence,
        timestamp=time.monotonic(),
        frame_width=frame_width,
        frame_height=frame_height,
        yaw_rad=yaw_rad,
    )


def detection_result(
    *faces: FaceDetection, selected: FaceDetection | None = None
) -> DetectionResult:
    global _TIMESTAMP
    _TIMESTAMP += 1.0
    face_tuple = tuple(faces)
    return DetectionResult(
        timestamp=_TIMESTAMP,
        frame_width=640,
        frame_height=480,
        faces=face_tuple,
        selected_face=selected if selected is not None else (face_tuple[0] if face_tuple else None),
        inference_time_ms=1.0,
    )


def session_config(**overrides) -> CalibrationSessionConfig:
    payload = {
        "profile_name": "Desk calibration",
        "profile_type": CalibrationProfileType.personalised,
        "camera_index": 0,
        "camera_resolution": CameraResolution(width=640, height=480),
        "real_face_width_m": 0.145,
        "reference_distance_m": 1.0,
        "principal_point": PrincipalPoint(x=320.0, y=240.0),
        "required_valid_samples": 60,
        "min_confidence": 0.7,
        "min_face_width_px": 40.0,
        "max_abs_yaw_rad": math.radians(30),
    }
    payload.update(overrides)
    return CalibrationSessionConfig(**payload)


def test_calibration_cannot_complete_with_insufficient_valid_samples(tmp_path: Path) -> None:
    manager = CalibrationManager(CalibrationProfileStore(tmp_path / "profiles.json"))
    manager.start_session(session_config())

    for _ in range(10):
        assert manager.ingest_detection_result(detection_result(make_face()))

    result = manager.complete_session()

    assert result.completed is False
    assert result.reason == "insufficient_valid_samples"


def test_outliers_do_not_strongly_alter_focal_length(tmp_path: Path) -> None:
    manager = CalibrationManager(CalibrationProfileStore(tmp_path / "profiles.json"))
    manager.start_session(
        session_config(
            required_valid_samples=60,
            max_width_change_ratio=10.0,
        )
    )

    for _ in range(60):
        assert manager.ingest_detection_result(detection_result(make_face(width=100.0)))
    for _ in range(5):
        assert manager.ingest_detection_result(detection_result(make_face(width=300.0, x=170.0)))

    result = manager.complete_session()

    assert result.completed is True
    assert result.profile is not None
    assert result.profile.median_face_width_px == 100.0
    assert result.profile.focal_length_px == pytest_approx(100.0 / 0.145)
    assert result.profile.accepted_samples == 60


def test_sample_acceptance_rejection_reasons(tmp_path: Path) -> None:
    manager = CalibrationManager(CalibrationProfileStore(tmp_path / "profiles.json"))
    manager.start_session(session_config(required_valid_samples=2))

    assert not manager.ingest_detection_result(detection_result())
    assert (
        manager.status().latest_rejection_reason
        == CalibrationSampleRejectionReason.not_exactly_one_face
    )

    low_conf = make_face(confidence=0.2)
    assert not manager.ingest_detection_result(detection_result(low_conf))
    assert (
        manager.status().latest_rejection_reason == CalibrationSampleRejectionReason.low_confidence
    )

    narrow = make_face(width=10)
    assert not manager.ingest_detection_result(detection_result(narrow))
    assert (
        manager.status().latest_rejection_reason
        == CalibrationSampleRejectionReason.face_width_too_small
    )

    yawed = make_face(yaw_rad=math.radians(45))
    assert not manager.ingest_detection_result(detection_result(yawed))
    assert (
        manager.status().latest_rejection_reason
        == CalibrationSampleRejectionReason.excessive_head_rotation
    )

    first = make_face()
    assert manager.ingest_detection_result(detection_result(first))
    shifted = make_face(x=500)
    assert not manager.ingest_detection_result(detection_result(shifted))
    assert (
        manager.status().latest_rejection_reason == CalibrationSampleRejectionReason.unstable_face
    )


def test_profiles_survive_restart_and_active_profile_scales(tmp_path: Path) -> None:
    path = tmp_path / "profiles.json"
    manager = CalibrationManager(CalibrationProfileStore(path))
    manager.start_session(session_config(required_valid_samples=3))
    for _ in range(3):
        assert manager.ingest_detection_result(detection_result(make_face(width=100)))
    result = manager.complete_session()
    assert result.profile is not None

    restarted = CalibrationManager(CalibrationProfileStore(path))
    profiles = restarted.list_profiles()
    assert len(profiles) == 1
    assert profiles[0].profile_id == result.profile.profile_id

    assert restarted.activate_profile(result.profile.profile_id)
    active = restarted.active_profile(CameraResolution(width=320, height=240))
    assert active is not None
    assert active.scaled_from_native_resolution is True
    assert active.effective_focal_length_px == pytest_approx(result.profile.focal_length_px * 0.5)


def test_corrupt_profile_file_is_handled_safely(tmp_path: Path) -> None:
    path = tmp_path / "profiles.json"
    path.write_text("{not valid json", encoding="utf-8")
    store = CalibrationProfileStore(path)

    assert store.load_profiles() == []
    assert not path.exists()
    assert path.with_suffix(".json.corrupt").exists()
    assert store.status().state == "corrupt_quarantined"
    assert store.status().warning == "calibration_json_corrupt"


def test_save_failure_preserves_previous_profiles(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "profiles.json"
    store = CalibrationProfileStore(path)
    manager = CalibrationManager(store)
    manager.start_session(session_config(required_valid_samples=3))
    for _ in range(3):
        assert manager.ingest_detection_result(detection_result(make_face(width=100)))
    result = manager.complete_session()
    assert result.profile is not None
    original = path.read_text(encoding="utf-8")

    def fail_replace(src, dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr("app.calibration.os.replace", fail_replace)
    updated = result.profile.__class__(
        **{**result.profile.__dict__, "profile_name": "updated name"}
    )
    try:
        store.upsert_profile(updated)
    except OSError:
        pass

    assert path.read_text(encoding="utf-8") == original
    assert json.loads(original)["profiles"][0]["profile_name"] == "Desk calibration"


def test_calibration_complete_reports_save_failure_without_overwrite(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "profiles.json"
    store = CalibrationProfileStore(path)
    manager = CalibrationManager(store)
    manager.start_session(session_config(required_valid_samples=1))
    assert manager.ingest_detection_result(detection_result(make_face()))
    initial = manager.complete_session()
    assert initial.completed is True
    original = path.read_bytes()

    manager.start_session(session_config(required_valid_samples=1, profile_name="replacement"))
    assert manager.ingest_detection_result(detection_result(make_face(width=101)))

    def fail_replace(src, dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr("app.calibration.os.replace", fail_replace)

    failed = manager.complete_session()

    assert failed.completed is False
    assert failed.reason == "profile_save_failed"
    assert path.read_bytes() == original
    assert store.status().warning == "calibration_profile_save_failed"


def test_calibration_sample_history_is_bounded(tmp_path: Path) -> None:
    manager = CalibrationManager(CalibrationProfileStore(tmp_path / "bounded.json"))
    manager.start_session(session_config(required_valid_samples=1))

    accepted = [manager.ingest_detection_result(detection_result(make_face())) for _ in range(62)]
    status = manager.status()

    assert sum(accepted) == 61
    assert status.accepted_samples == 61
    assert (
        status.latest_rejection_reason == CalibrationSampleRejectionReason.sample_capacity_reached
    )


def test_corrupt_calibration_state_is_exposed_by_api(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "api_corrupt.json"
    path.write_text("{broken", encoding="utf-8")
    manager = CalibrationManager(CalibrationProfileStore(path))

    with TestClient(app) as client:
        with monkeypatch.context() as context:
            context.setattr("app.main.calibration_manager", manager)
            response = client.get("/api/calibration/profiles")

    assert response.status_code == 200
    assert [profile["profile_id"] for profile in response.json()["profiles"]] == ["builtin-generic"]
    assert response.json()["storage_state"] == "corrupt_quarantined"
    assert response.json()["warning"] == "calibration_json_corrupt"


def test_calibration_api_lifecycle(tmp_path: Path, monkeypatch) -> None:
    from app.calibration import CalibrationProfileStore

    manager = CalibrationManager(CalibrationProfileStore(tmp_path / "api_profiles.json"))
    monkeypatch.setattr("app.main.calibration_manager", manager)

    class FakeCameraManager:
        def status(self):
            from app.camera import CameraRuntimeStatus

            return CameraRuntimeStatus(
                state="running",
                selected_index=0,
                requested_width=640,
                requested_height=480,
                requested_fps=30,
                captured_frame_count=1,
                camera_fps=30,
                capture_failures=0,
                latest_frame_timestamp=1.0,
                latest_frame_width=640,
                latest_frame_height=480,
                backend_name="mock",
                last_error=None,
                thread_alive=True,
            )

        def stop(self):
            return self.status()

    class FakeProcessingService:
        def start(self) -> None:
            return

        def stop(self) -> None:
            return

        def status(self):
            from app.detection import DetectorMetrics
            from app.processing import ProcessingStatus

            face = make_face(width=100)
            result = detection_result(face)
            return ProcessingStatus(
                state="running",
                camera_state="running",
                detector_loaded=True,
                last_error=None,
                processed_frame_count=1,
                last_frame_sequence=None,
                metrics=DetectorMetrics(),
                latest_result=result,
            )

    monkeypatch.setattr("app.main.camera_manager", FakeCameraManager())
    monkeypatch.setattr("app.main.processing_service", FakeProcessingService())

    with TestClient(app) as client:
        start = client.post(
            "/api/calibration/start",
            json={
                "profile_name": "api profile",
                "profile_type": "personalised",
                "known_distance_m": 1.0,
                "face_width_m": 0.145,
                "required_valid_samples": 3,
            },
        )
        for _ in range(3):
            status = client.get("/api/calibration/status")
        complete = client.post("/api/calibration/complete")
        profiles = client.get("/api/calibration/profiles")
        profile_id = complete.json()["profile"]["profile_id"]
        activate = client.post(f"/api/calibration/profiles/{profile_id}/activate")
        delete = client.delete(f"/api/calibration/profiles/{profile_id}")

    assert start.status_code == 200
    assert status.json()["can_complete"] is True
    assert complete.json()["completed"] is True
    assert len(profiles.json()["profiles"]) == 2
    assert profiles.json()["profiles"][0]["profile_id"] == "builtin-generic"
    assert activate.json()["activated"] is True
    assert delete.json()["deleted"] is True


def test_builtin_generic_profile_can_activate_but_not_delete() -> None:
    with TestClient(app) as client:
        activate = client.post("/api/calibration/profiles/builtin-generic/activate")
        delete = client.delete("/api/calibration/profiles/builtin-generic")

    assert activate.status_code == 200
    assert activate.json()["activated"] is True
    assert activate.json()["active_profile"]["profile"]["profile_type"] == "generic"
    assert delete.status_code == 400


def pytest_approx(value: float):
    import pytest

    return pytest.approx(value)
