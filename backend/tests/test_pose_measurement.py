from __future__ import annotations

import math
import time

import numpy as np

from app.calibration import (
    ActiveCalibrationProfile,
    CalibrationProfile,
    CalibrationProfileType,
    CameraResolution,
    PrincipalPoint,
)
from app.camera import CameraRuntimeStatus, FrameSnapshot
from app.detection import FaceDetection
from app.measurement import (
    FaceMeasurementService,
    GuidanceState,
    MeasurementSettings,
    MeasurementWarning,
    StabilityState,
)
from app.pose import (
    CANONICAL_FACE_MODEL_3D,
    FacePoseEstimator,
    FacePoseService,
    HeadPoseResult,
    PoseRejectionReason,
    estimate_pose_from_landmarks,
)


class SequenceCamera:
    def __init__(self) -> None:
        self.sequence = 0

    def latest_frame(self) -> FrameSnapshot:
        self.sequence += 1
        return FrameSnapshot(
            sequence=self.sequence,
            timestamp=float(self.sequence),
            width=640,
            height=480,
            frame=np.zeros((480, 640, 3), dtype=np.uint8),
        )

    def status(self) -> CameraRuntimeStatus:
        return CameraRuntimeStatus(
            state="running",
            selected_index=0,
            requested_width=640,
            requested_height=480,
            requested_fps=30,
            captured_frame_count=self.sequence,
            camera_fps=30,
            capture_failures=0,
            latest_frame_timestamp=float(self.sequence),
            latest_frame_width=640,
            latest_frame_height=480,
            backend_name="mock",
            last_error=None,
            thread_alive=True,
        )


class CountingPoseEstimator(FacePoseEstimator):
    def __init__(self, *, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    def estimate(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> HeadPoseResult:
        self.calls += 1
        if self.fail:
            raise RuntimeError("pose failed")
        return HeadPoseResult(
            yaw_rad=0.1,
            pitch_rad=0.0,
            roll_rad=0.0,
            confidence=0.9,
            valid=True,
            rejection_reason=PoseRejectionReason.none,
            timestamp=timestamp or 0.0,
            frame_width=frame_bgr.shape[1],
            frame_height=frame_bgr.shape[0],
        )


def active_profile(
    *,
    profile_type: CalibrationProfileType = CalibrationProfileType.personalised,
    quality_score: float = 95.0,
) -> ActiveCalibrationProfile:
    profile = CalibrationProfile(
        profile_id="p1",
        profile_name="test",
        profile_type=profile_type,
        camera_index=0,
        camera_resolution=CameraResolution(width=640, height=480),
        real_face_width_m=0.145,
        reference_distance_m=1.0,
        focal_length_px=800.0,
        principal_point=PrincipalPoint(x=320.0, y=240.0),
        accepted_samples=60,
        rejected_samples=0,
        median_face_width_px=116.0,
        face_width_stddev_px=1.0,
        quality_score=quality_score,
        created_timestamp="2026-01-01T00:00:00+00:00",
        updated_timestamp="2026-01-01T00:00:00+00:00",
    )
    return ActiveCalibrationProfile(
        profile=profile,
        effective_focal_length_px=800.0,
        scaled_from_native_resolution=False,
    )


def face(
    *,
    distance_m: float = 1.16,
    timestamp: float = 1.0,
    confidence: float = 0.9,
    x: float | None = None,
    track_id: int | None = None,
) -> FaceDetection:
    width = 116.0 / distance_m
    face_x = 320.0 - width / 2.0 if x is None else x
    return FaceDetection(
        x=face_x,
        y=120.0,
        width=width,
        height=140.0,
        center_x=face_x + width / 2.0,
        center_y=190.0,
        confidence=confidence,
        timestamp=timestamp,
        frame_width=640,
        frame_height=480,
        track_id=track_id,
    )


def pose(yaw_rad: float, confidence: float = 0.9, valid: bool = True) -> HeadPoseResult:
    return HeadPoseResult(
        yaw_rad=yaw_rad,
        pitch_rad=0.0,
        roll_rad=0.0,
        confidence=confidence,
        valid=valid,
        rejection_reason=PoseRejectionReason.none
        if valid
        else PoseRejectionReason.solve_pnp_failed,
        timestamp=1.0,
        frame_width=640,
        frame_height=480,
    )


def test_solve_pnp_pose_from_synthetic_landmarks() -> None:
    import cv2

    frame_width = 640
    frame_height = 480
    yaw = math.radians(12)
    rotation_vector = np.array([[0.0], [yaw], [0.0]], dtype=np.float64)
    translation_vector = np.array([[0.0], [0.0], [600.0]], dtype=np.float64)
    camera_matrix = np.array(
        [[640.0, 0.0, 320.0], [0.0, 640.0, 240.0], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )
    projected, _ = cv2.projectPoints(
        CANONICAL_FACE_MODEL_3D,
        rotation_vector,
        translation_vector,
        camera_matrix,
        np.zeros((4, 1), dtype=np.float64),
    )
    landmarks = {
        index: tuple(point)
        for index, point in zip(
            (1, 152, 33, 263, 61, 291),
            projected.reshape(-1, 2),
            strict=True,
        )
    }

    result = estimate_pose_from_landmarks(
        landmarks_px=landmarks,
        frame_width=frame_width,
        frame_height=frame_height,
        timestamp=1.0,
    )

    assert result.valid is True
    assert result.yaw_rad == pytest_approx(yaw, abs=0.03)
    assert result.confidence > 0.95


def test_pose_service_runs_at_lower_frequency_and_survives_failure() -> None:
    camera = SequenceCamera()
    estimator = CountingPoseEstimator()
    service = FacePoseService(camera_manager=camera, estimator=estimator, every_n_frames=3)

    service.start()
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline and estimator.calls < 2:
        time.sleep(0.01)
    status = service.status()
    service.stop()

    assert estimator.calls >= 2
    assert status["processed_frames"] == estimator.calls
    assert status["processed_frames"] < camera.sequence

    failing = CountingPoseEstimator(fail=True)
    failed_service = FacePoseService(
        camera_manager=SequenceCamera(), estimator=failing, every_n_frames=1
    )
    failed_service.start()
    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline and failed_service.latest_pose() is None:
        time.sleep(0.01)
    failed_pose = failed_service.latest_pose()
    failed_service.stop()

    assert failed_pose is not None
    assert failed_pose.valid is False
    assert failed_pose.rejection_reason == PoseRejectionReason.solve_pnp_failed


def test_measurement_keeps_raw_and_yaw_corrected_distances_separate() -> None:
    service = FaceMeasurementService()
    yaw = math.radians(30)

    result = service.estimate(face=face(), calibration=active_profile(), pose=pose(yaw))

    assert result.valid is True
    assert result.raw_distance_m == pytest_approx(1.16)
    assert result.yaw_corrected_distance_m == pytest_approx(1.16 * math.cos(yaw))
    assert result.correction_applied is True
    assert result.guidance_state == GuidanceState.yaw_active


def test_extreme_yaw_skips_correction_and_avoids_extreme_distance_change() -> None:
    service = FaceMeasurementService()

    result = service.estimate(
        face=face(),
        calibration=active_profile(),
        pose=pose(math.radians(80)),
    )

    assert result.valid is True
    assert result.correction_applied is False
    assert result.raw_distance_m == result.yaw_corrected_distance_m
    assert result.guidance_state == GuidanceState.face_forward


def test_pose_unavailable_uses_basic_estimate() -> None:
    service = FaceMeasurementService()

    result = service.estimate(face=face(), calibration=active_profile(), pose=None)

    assert result.valid is True
    assert result.correction_applied is False
    assert result.raw_distance_m == result.yaw_corrected_distance_m
    assert result.guidance_state == GuidanceState.pose_unavailable


def test_yaw_correction_can_be_disabled() -> None:
    service = FaceMeasurementService(
        settings=MeasurementSettings(yaw_correction_enabled=False),
    )

    result = service.estimate(
        face=face(),
        calibration=active_profile(),
        pose=pose(math.radians(20)),
    )

    assert result.correction_applied is False
    assert result.raw_distance_m == result.yaw_corrected_distance_m


def test_single_distance_outlier_does_not_cause_large_visual_jump() -> None:
    service = FaceMeasurementService(
        settings=MeasurementSettings(
            acquiring_valid_samples=1,
            ema_alpha=1.0,
            max_distance_rate_m_s=5.0,
        )
    )
    profile = active_profile()
    for timestamp in (1.0, 2.0, 3.0):
        stable = service.estimate(
            face=face(distance_m=1.0, timestamp=timestamp, track_id=1),
            calibration=profile,
            pose=None,
        )

    outlier = service.estimate(
        face=face(distance_m=3.0, timestamp=4.0, track_id=1),
        calibration=profile,
        pose=None,
    )

    assert stable.filtered_distance_m == pytest_approx(1.0)
    assert outlier.filtered_distance_m is not None
    assert abs(outlier.filtered_distance_m - stable.filtered_distance_m) < 0.15
    assert MeasurementWarning.outlier_rejected in outlier.active_warnings
    assert outlier.stability_state == StabilityState.unstable


def test_genuine_movement_is_followed_without_excessive_lag() -> None:
    service = FaceMeasurementService(
        settings=MeasurementSettings(
            acquiring_valid_samples=1,
            ema_alpha=0.55,
            median_window_size=3,
            max_distance_rate_m_s=2.5,
        )
    )
    profile = active_profile()

    result = None
    for index, distance in enumerate((1.0, 1.1, 1.2, 1.3, 1.4, 1.5), start=1):
        result = service.estimate(
            face=face(distance_m=distance, timestamp=float(index), track_id=1),
            calibration=profile,
            pose=None,
        )

    assert result is not None
    assert result.filtered_distance_m is not None
    assert 1.25 < result.filtered_distance_m < 1.55
    assert MeasurementWarning.rate_limited not in result.active_warnings


def test_face_loss_marks_stale_then_clears_measurement() -> None:
    clock = [1.0]
    service = FaceMeasurementService(
        settings=MeasurementSettings(acquiring_valid_samples=1),
        clock_fn=lambda: clock[0],
    )
    profile = active_profile()
    tracked = service.estimate(
        face=face(distance_m=1.2, timestamp=1.0, track_id=1),
        calibration=profile,
        pose=None,
    )
    assert tracked.filtered_distance_m is not None

    clock[0] = 1.5
    stale = service.estimate(face=None, calibration=profile, pose=None)
    assert stale.stability_state == StabilityState.lost
    assert stale.filtered_distance_m is not None
    assert stale.valid is False
    assert MeasurementWarning.stale_measurement in stale.active_warnings

    clock[0] = 4.0
    cleared = service.estimate(face=None, calibration=profile, pose=None)
    assert cleared.stability_state == StabilityState.lost
    assert cleared.filtered_distance_m is None
    assert cleared.likely_lower_distance_m is None


def test_state_transitions_from_no_face_to_tracking_and_lost() -> None:
    clock = [0.0]
    service = FaceMeasurementService(clock_fn=lambda: clock[0])
    profile = active_profile()

    no_face = service.estimate(face=None, calibration=profile, pose=None)
    assert no_face.stability_state == StabilityState.no_face

    states = []
    for timestamp in (1.0, 2.0, 3.0):
        clock[0] = timestamp
        result = service.estimate(
            face=face(distance_m=1.0, timestamp=timestamp, track_id=1),
            calibration=profile,
            pose=None,
        )
        states.append(result.stability_state)

    assert states == [
        StabilityState.acquiring,
        StabilityState.acquiring,
        StabilityState.tracking,
    ]

    clock[0] = 3.2
    lost = service.estimate(face=None, calibration=profile, pose=None)
    assert lost.stability_state == StabilityState.lost
    assert MeasurementWarning.lost_face in lost.active_warnings


def test_quality_decreases_under_poor_conditions() -> None:
    good_service = FaceMeasurementService(settings=MeasurementSettings(acquiring_valid_samples=1))
    poor_service = FaceMeasurementService(settings=MeasurementSettings(acquiring_valid_samples=1))
    good = good_service.estimate(
        face=face(distance_m=1.0, timestamp=1.0, confidence=0.95, track_id=1),
        calibration=active_profile(),
        pose=pose(0.0),
    )
    poor = poor_service.estimate(
        face=face(distance_m=2.9, timestamp=1.0, confidence=0.40, x=1.0, track_id=5),
        calibration=active_profile(
            profile_type=CalibrationProfileType.generic,
            quality_score=45.0,
        ),
        pose=pose(math.radians(32)),
    )

    assert poor.quality_score < good.quality_score
    assert MeasurementWarning.low_detector_confidence in poor.active_warnings
    assert MeasurementWarning.generic_calibration in poor.active_warnings
    assert MeasurementWarning.face_near_frame_boundary in poor.active_warnings
    assert MeasurementWarning.high_yaw in poor.active_warnings


def test_face_size_boundary_and_rotation_publish_specific_warnings() -> None:
    service = FaceMeasurementService()
    profile = active_profile()
    small = FaceDetection(
        x=300.0,
        y=160.0,
        width=40.0,
        height=80.0,
        center_x=320.0,
        center_y=200.0,
        confidence=0.9,
        timestamp=1.0,
        frame_width=640,
        frame_height=480,
        track_id=1,
    )
    close = FaceDetection(
        x=110.0,
        y=20.0,
        width=420.0,
        height=440.0,
        center_x=320.0,
        center_y=240.0,
        confidence=0.9,
        timestamp=2.0,
        frame_width=640,
        frame_height=480,
        track_id=1,
    )
    boundary_base = face(timestamp=3.0, x=0.0, track_id=1)
    boundary = FaceDetection(
        **{
            **boundary_base.__dict__,
            "center_x": boundary_base.width / 2.0,
        }
    )

    small_result = service.estimate(face=small, calibration=profile, pose=None)
    close_result = service.estimate(face=close, calibration=profile, pose=None)
    boundary_result = service.estimate(face=boundary, calibration=profile, pose=None)
    rotated_result = service.estimate(
        face=face(timestamp=4.0, track_id=1),
        calibration=profile,
        pose=pose(math.radians(25.0)),
    )

    assert MeasurementWarning.face_too_small in small_result.active_warnings
    assert MeasurementWarning.face_too_close in close_result.active_warnings
    assert MeasurementWarning.face_near_frame_boundary in boundary_result.active_warnings
    assert MeasurementWarning.high_yaw in rotated_result.active_warnings


def pytest_approx(value: float, **kwargs):
    import pytest

    return pytest.approx(value, **kwargs)
