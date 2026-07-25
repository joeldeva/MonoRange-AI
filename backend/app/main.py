import asyncio
import logging
import math
import time
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import psutil
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.adaptive import (
    AdaptiveInputs,
    AdaptiveScheduler,
    OperatingModeController,
    SchedulerConfig,
    SchedulerParameters,
    SchedulerStatus,
)
from app.annotation import AnnotationOverlay, encode_jpeg, render_annotated_frame
from app.benchmark import (
    BenchmarkSample,
    BenchmarkService,
    BenchmarkSession,
    BenchmarkTestCase,
    ground_truth_angle_deg,
)
from app.calibration import (
    ActiveCalibrationProfile,
    CalibrationManager,
    CalibrationProfile,
    CalibrationProfileStore,
    CalibrationProfileType,
    CalibrationSessionConfig,
    CameraResolution,
    PrincipalPoint,
)
from app.camera import CameraConfig, CameraManager
from app.delivery import RenderStatsTracker
from app.detection import (
    DetectionResult,
    FaceDetection,
    FaceKeypoint,
    FaceSelectionMode,
    MediaPipeFaceDetector,
)
from app.frame_quality import FrameQualityResult, assess_frame_quality
from app.logging import configure_logging
from app.measurement import FaceMeasurementResult, FaceMeasurementService, MeasurementSettings
from app.pose import FacePoseService, HeadPoseResult, MediaPipeFacePoseEstimator
from app.processing import FaceProcessingService
from app.runtime import ProcessingMode, RuntimeSettingsManager, RuntimeSettingsPatch
from app.schemas import (
    ActiveCalibrationProfileResponse,
    BenchmarkSampleResponse,
    BenchmarkSessionResponse,
    BenchmarkStartRequest,
    BenchmarkSummaryResponse,
    BenchmarkTestCaseResponse,
    CalibrationActivateResponse,
    CalibrationCompleteResponse,
    CalibrationProfileResponse,
    CalibrationProfilesResponse,
    CalibrationSessionStatusResponse,
    CalibrationStartRequest,
    CameraInfo,
    CameraListResponse,
    CameraStartRequest,
    CameraStatusResponse,
    DeleteResponse,
    DetectorMetricsResponse,
    FaceDetectionResponse,
    FaceKeypointResponse,
    FrameQualityResponse,
    HeadPoseResponse,
    HealthResponse,
    MeasurementStatusResponse,
    MetricsSnapshotResponse,
    PoseStatusResponse,
    ProcessingStatusResponse,
    SchedulerParametersResponse,
    SchedulerStatusResponse,
    SettingsPatchRequest,
    SettingsResponse,
    SystemMetricsResponse,
    VersionResponse,
)
from app.settings import get_settings

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)
BUILTIN_GENERIC_PROFILE_ID = "builtin-generic"
BUILTIN_GENERIC_PROFILE_TIMESTAMP = datetime.now(UTC).isoformat()
camera_manager = CameraManager(
    browser_frame_timeout_seconds=settings.browser_camera_frame_timeout_seconds
)
processing_service = FaceProcessingService(camera_manager=camera_manager)
runtime_settings = RuntimeSettingsManager()
render_stats = RenderStatsTracker()
process = psutil.Process()
pose_service = FacePoseService(
    camera_manager=camera_manager,
    every_n_frames=settings.pose_every_n_frames,
)


def _apply_operating_parameters(parameters: SchedulerParameters) -> None:
    detector_setter = getattr(processing_service, "set_frame_interval", None)
    if callable(detector_setter):
        detector_setter(parameters.detector_frame_interval)
    pose_setter = getattr(pose_service, "set_frame_interval", None)
    if callable(pose_setter):
        pose_setter(parameters.landmark_frame_interval)


mode_controller = OperatingModeController(
    scheduler=AdaptiveScheduler(
        SchedulerConfig(
            target_fps=settings.adaptive_target_fps,
            min_change_interval_s=settings.adaptive_min_change_interval_seconds,
        )
    ),
    apply_parameters=_apply_operating_parameters,
)
measurement_service = FaceMeasurementService(
    settings=MeasurementSettings(
        yaw_correction_enabled=settings.yaw_correction_enabled,
        min_pose_confidence=settings.min_pose_confidence,
        max_safe_abs_yaw_rad=math.radians(settings.max_safe_abs_yaw_degrees),
        median_window_size=settings.measurement_median_window_size,
        mad_window_size=settings.measurement_mad_window_size,
        mad_threshold=settings.measurement_mad_threshold,
        ema_alpha=settings.measurement_ema_alpha,
        enable_kalman_filter=settings.measurement_enable_kalman_filter,
        max_distance_rate_m_s=settings.measurement_max_distance_rate_m_s,
        max_angle_rate_rad_s=math.radians(settings.measurement_max_angle_rate_deg_s),
        stale_hold_seconds=settings.measurement_stale_hold_seconds,
        stale_clear_seconds=settings.measurement_stale_clear_seconds,
        min_uncertainty_m=settings.measurement_min_uncertainty_m,
    )
)
calibration_manager = CalibrationManager(
    CalibrationProfileStore(settings.calibration_profiles_path)
)
process.cpu_percent(interval=None)
benchmark_service = BenchmarkService(
    storage_dir=settings.benchmark_sessions_path,
    sample_provider=lambda: _benchmark_sample(),
)


async def _adaptive_scheduler_loop() -> None:
    previous_dropped_frames = processing_service.status().dropped_frames
    previous_track_id: int | None = None
    while True:
        await asyncio.sleep(settings.adaptive_evaluation_interval_seconds)
        if runtime_settings.snapshot().active_mode != ProcessingMode.adaptive:
            continue

        camera_status = camera_manager.status()
        processing_status = processing_service.status()
        detection = processing_status.latest_result
        selected_face = None if detection is None else detection.selected_face
        now = time.monotonic()
        detection_age = None if detection is None else max(0.0, now - detection.timestamp)
        face_present = (
            selected_face is not None and detection_age is not None and detection_age < 1.0
        )
        face_size_ratio = 0.0
        tracking_stability = 0.0
        current_track_id = None
        if face_present and selected_face is not None:
            current_track_id = selected_face.track_id
            face_size_ratio = selected_face.width / max(1, selected_face.frame_width)
            continuity = (
                1.0 if previous_track_id is None or current_track_id == previous_track_id else 0.25
            )
            tracking_stability = max(
                0.0,
                min(1.0, selected_face.confidence * 0.7 + continuity * 0.3),
            )
        previous_track_id = current_track_id

        recent_dropped = max(0, processing_status.dropped_frames - previous_dropped_frames)
        previous_dropped_frames = processing_status.dropped_frames
        pose = pose_service.latest_pose()
        previous_parameters = mode_controller.status().parameters
        scheduler_status = mode_controller.evaluate(
            AdaptiveInputs(
                camera_fps=camera_status.camera_fps,
                detector_fps=processing_status.metrics.detector_fps,
                processing_latency_ms=processing_status.metrics.inference_time_ms,
                cpu_utilisation_percent=max(0.0, float(process.cpu_percent(interval=None))),
                tracking_stability=tracking_stability,
                face_present=face_present,
                face_lost=not face_present,
                recent_yaw_rad=(pose.yaw_rad if pose is not None and pose.valid else None),
                face_size_ratio=face_size_ratio,
                recent_dropped_frames=recent_dropped,
            )
        )
        if scheduler_status.parameters != previous_parameters:
            logger.info(
                "adaptive_scheduler_changed decision=%s policy=%s reason=%s",
                scheduler_status.last_decision,
                scheduler_status.policy,
                scheduler_status.reason,
            )


def _try_load_face_detector() -> None:
    try:
        selection_mode = FaceSelectionMode(settings.face_selection_mode)
    except ValueError:
        logger.warning("invalid_face_selection_mode mode=%s", settings.face_selection_mode)
        selection_mode = FaceSelectionMode.largest

    try:
        detector = MediaPipeFaceDetector(
            model_path=settings.face_detector_model_path,
            min_detection_confidence=settings.min_detection_confidence,
            selection_mode=selection_mode,
        )
    except FileNotFoundError as exc:
        logger.warning("face_detector_model_missing error=%s", exc)
        return
    except Exception as exc:  # pragma: no cover - native MediaPipe load failures vary by host
        logger.warning("face_detector_load_failed error=%s", exc)
        return
    processing_service.set_detector(detector)


def _try_load_pose_estimator() -> None:
    try:
        estimator = MediaPipeFacePoseEstimator(
            model_path=settings.face_landmarker_model_path,
            min_pose_confidence=settings.min_pose_confidence,
        )
    except FileNotFoundError as exc:
        logger.warning("face_landmarker_model_missing error=%s", exc)
        return
    except Exception as exc:  # pragma: no cover - native MediaPipe load failures vary by host
        logger.warning("face_landmarker_load_failed error=%s", exc)
        return
    pose_service.set_estimator(estimator)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("application_startup")
    _try_load_face_detector()
    _try_load_pose_estimator()
    calibration_manager.list_profiles()
    processing_service.start()
    pose_service.start()
    mode_controller.set_mode(runtime_settings.snapshot().active_mode, runtime_settings.snapshot())
    scheduler_task = asyncio.create_task(_adaptive_scheduler_loop())
    try:
        yield
    finally:
        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task
        pose_service.stop()
        processing_service.stop()
        camera_manager.stop()
        logger.info("application_shutdown")


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        ok=True,
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@app.get("/api/version", response_model=VersionResponse)
async def version() -> VersionResponse:
    return VersionResponse(name=settings.app_name, version=settings.app_version)


def _camera_status_response() -> CameraStatusResponse:
    return CameraStatusResponse.model_validate(camera_manager.status().__dict__)


def _face_keypoint_response(keypoint: FaceKeypoint) -> FaceKeypointResponse:
    return FaceKeypointResponse(name=keypoint.name, x=keypoint.x, y=keypoint.y)


def _face_detection_response(face: FaceDetection) -> FaceDetectionResponse:
    return FaceDetectionResponse(
        x=face.x,
        y=face.y,
        width=face.width,
        height=face.height,
        center_x=face.center_x,
        center_y=face.center_y,
        confidence=face.confidence,
        timestamp=face.timestamp,
        frame_width=face.frame_width,
        frame_height=face.frame_height,
        keypoints=[_face_keypoint_response(keypoint) for keypoint in face.keypoints],
        track_id=face.track_id,
        yaw_rad=face.yaw_rad,
    )


def _head_pose_response(pose: HeadPoseResult) -> HeadPoseResponse:
    return HeadPoseResponse(
        yaw_rad=pose.yaw_rad,
        pitch_rad=pose.pitch_rad,
        roll_rad=pose.roll_rad,
        confidence=pose.confidence,
        valid=pose.valid,
        rejection_reason=str(pose.rejection_reason),
        timestamp=pose.timestamp,
        frame_width=pose.frame_width,
        frame_height=pose.frame_height,
    )


def _measurement_response(result: FaceMeasurementResult) -> MeasurementStatusResponse:
    return MeasurementStatusResponse(
        raw_distance_m=result.raw_distance_m,
        filtered_distance_m=result.filtered_distance_m,
        yaw_corrected_distance_m=result.yaw_corrected_distance_m,
        angle_rad=result.angle_rad,
        filtered_angle_rad=result.filtered_angle_rad,
        angle_deg=result.angle_deg,
        filtered_angle_deg=result.filtered_angle_deg,
        lateral_offset_m=result.lateral_offset_m,
        correction_applied=result.correction_applied,
        correction_skip_reason=str(result.correction_skip_reason),
        guidance_state=str(result.guidance_state),
        quality_score=result.quality_score,
        likely_lower_distance_m=result.likely_lower_distance_m,
        likely_upper_distance_m=result.likely_upper_distance_m,
        stability_state=str(result.stability_state),
        active_warnings=[str(warning) for warning in result.active_warnings],
        latest_detection_age_s=result.latest_detection_age_s,
        valid=result.valid,
        rejection_reason=result.rejection_reason,
        yaw_rad=result.yaw_rad,
        pose_confidence=result.pose_confidence,
    )


def _scheduler_status_response(status: SchedulerStatus | None = None) -> SchedulerStatusResponse:
    current = status or mode_controller.status()
    return SchedulerStatusResponse(
        enabled=current.enabled,
        policy=str(current.policy),
        parameters=SchedulerParametersResponse(**current.parameters.__dict__),
        last_decision=current.last_decision,
        reason=current.reason,
        time_since_last_change_s=current.time_since_last_change_s,
    )


def _frame_quality_response(result: FrameQualityResult) -> FrameQualityResponse:
    return FrameQualityResponse(
        valid=result.valid,
        mean_luminance=result.mean_luminance,
        contrast=result.contrast,
        subject_luminance=result.subject_luminance,
        background_luminance=result.background_luminance,
        warnings=list(result.warnings),
        reason=result.reason,
    )


def _settings_response() -> SettingsResponse:
    current = runtime_settings.snapshot()
    return SettingsResponse(
        active_mode=str(current.active_mode),
        jpeg_quality=current.jpeg_quality,
        metrics_update_hz=current.metrics_update_hz,
        mjpeg_max_fps=current.mjpeg_max_fps,
        yaw_correction_enabled=current.yaw_correction_enabled,
        scheduler=_scheduler_status_response(),
    )


def _fresh_selected_face(result: DetectionResult | None) -> FaceDetection | None:
    if result is None or result.selected_face is None:
        return None
    max_age = max(0.5, settings.measurement_stale_hold_seconds)
    if time.monotonic() - result.timestamp > max_age:
        return None
    return result.selected_face


def _latest_measurement_context() -> tuple[
    FaceMeasurementResult,
    FaceDetection | None,
    ActiveCalibrationProfile | None,
]:
    processing_status = processing_service.status()
    result = processing_status.latest_result
    selected_face = _fresh_selected_face(result)
    active_profile = _active_profile_for_current_resolution()
    measurement = measurement_service.estimate(
        face=selected_face,
        calibration=active_profile,
        pose=pose_service.latest_pose(),
    )
    return measurement, selected_face, active_profile


def _metrics_snapshot() -> MetricsSnapshotResponse:
    camera_status = camera_manager.status()
    processing_status = processing_service.status()
    detection_result = processing_status.latest_result
    selected_face = _fresh_selected_face(detection_result)
    active_profile = _active_profile_for_current_resolution()
    pose = pose_service.latest_pose()
    measurement = measurement_service.estimate(
        face=selected_face,
        calibration=active_profile,
        pose=pose,
    )
    render_snapshot = render_stats.snapshot()
    frame_snapshot = camera_manager.latest_frame()
    frame_quality = assess_frame_quality(
        None if frame_snapshot is None else frame_snapshot.frame,
        selected_face=selected_face,
    )
    now_monotonic = time.monotonic()
    latest_timestamp = None
    if camera_status.latest_frame_timestamp is not None:
        latest_timestamp = camera_status.latest_frame_timestamp
    elif detection_result is not None:
        latest_timestamp = detection_result.timestamp
    end_to_end_latency_ms = (
        None if latest_timestamp is None else max(0.0, (now_monotonic - latest_timestamp) * 1000.0)
    )
    warnings = list(measurement.active_warnings)
    if camera_status.last_error:
        warnings.append(camera_status.last_error)
    if processing_status.last_error:
        warnings.append(processing_status.last_error)
    if (
        detection_result is not None
        and detection_result.selected_face is not None
        and selected_face is None
    ):
        warnings.append("stale_detection")
    if not processing_status.detector_loaded:
        warnings.append("face_detector_model_missing")
    pose_status_snapshot = pose_service.status()
    if not pose_status_snapshot["estimator_loaded"]:
        warnings.append("face_landmarker_model_missing")
    calibration_storage = calibration_manager.storage_status()
    if calibration_storage.warning:
        warnings.append(calibration_storage.warning)
    warnings.extend(frame_quality.warnings)

    face_count = (
        0 if detection_result is None or selected_face is None else len(detection_result.faces)
    )
    if face_count > 1:
        warnings.append("multiple_faces")
    if camera_status.state != "running":
        face_status = camera_status.state
    elif not processing_status.detector_loaded:
        face_status = "detector_unavailable"
    elif selected_face is not None:
        face_status = "face_tracked" if measurement.valid else "face_unstable"
    elif camera_status.state == "running":
        face_status = "no_face"
    else:
        face_status = camera_status.state

    memory = process.memory_info()
    return MetricsSnapshotResponse(
        camera_status=CameraStatusResponse.model_validate(camera_status.__dict__),
        face_status=face_status,
        face_count=face_count,
        selected_face=None if selected_face is None else _face_detection_response(selected_face),
        measurement=_measurement_response(measurement),
        pose=None if pose is None else _head_pose_response(pose),
        processing_state=processing_status.state,
        camera_fps=camera_status.camera_fps,
        detector_fps=processing_status.metrics.detector_fps,
        rendered_fps=render_snapshot.rendered_fps,
        inference_latency_ms=processing_status.metrics.inference_time_ms,
        end_to_end_latency_ms=end_to_end_latency_ms,
        dropped_frames=processing_status.dropped_frames,
        system=SystemMetricsResponse(
            cpu_percent=max(0.0, float(process.cpu_percent(interval=None))),
            memory_rss_mb=max(0.0, memory.rss / (1024.0 * 1024.0)),
        ),
        frame_quality=_frame_quality_response(frame_quality),
        active_calibration_profile=_active_calibration_response(active_profile),
        active_mode=str(runtime_settings.snapshot().active_mode),
        scheduler=_scheduler_status_response(),
        warnings=[str(warning) for warning in warnings],
        timestamp=time.time(),
    )


def _benchmark_sample() -> BenchmarkSample:
    snapshot = _metrics_snapshot()
    measurement = snapshot.measurement
    missing_detection = snapshot.selected_face is None
    return BenchmarkSample(
        timestamp=snapshot.timestamp,
        elapsed_seconds=0.0,
        valid=measurement.valid and not missing_detection,
        raw_distance_m=measurement.raw_distance_m,
        filtered_distance_m=measurement.filtered_distance_m,
        raw_angle_deg=measurement.angle_deg,
        filtered_angle_deg=measurement.filtered_angle_deg,
        lateral_offset_m=measurement.lateral_offset_m,
        camera_fps=snapshot.camera_fps,
        detector_fps=snapshot.detector_fps,
        latency_ms=snapshot.end_to_end_latency_ms,
        confidence=None if snapshot.selected_face is None else snapshot.selected_face.confidence,
        yaw_rad=measurement.yaw_rad,
        warnings=tuple(snapshot.warnings),
        missing_detection=missing_detection,
        snapshot_path=None,
    )


def _benchmark_test_case_response(
    test_case: BenchmarkTestCase | None,
) -> BenchmarkTestCaseResponse | None:
    return None if test_case is None else BenchmarkTestCaseResponse(**test_case.__dict__)


def _benchmark_sample_response(sample: BenchmarkSample) -> BenchmarkSampleResponse:
    return BenchmarkSampleResponse(
        timestamp=sample.timestamp,
        elapsed_seconds=sample.elapsed_seconds,
        valid=sample.valid,
        raw_distance_m=sample.raw_distance_m,
        filtered_distance_m=sample.filtered_distance_m,
        raw_angle_deg=sample.raw_angle_deg,
        filtered_angle_deg=sample.filtered_angle_deg,
        lateral_offset_m=sample.lateral_offset_m,
        camera_fps=sample.camera_fps,
        detector_fps=sample.detector_fps,
        latency_ms=sample.latency_ms,
        confidence=sample.confidence,
        yaw_rad=sample.yaw_rad,
        warnings=list(sample.warnings),
        missing_detection=sample.missing_detection,
        snapshot_path=sample.snapshot_path,
    )


def _benchmark_summary_response(session: BenchmarkSession) -> BenchmarkSummaryResponse:
    summary = session.summary
    return BenchmarkSummaryResponse(
        session_id=summary.session_id,
        state=str(summary.state),
        test_case=_benchmark_test_case_response(summary.test_case),
        sample_count=summary.sample_count,
        valid_sample_count=summary.valid_sample_count,
        invalid_sample_count=summary.invalid_sample_count,
        missing_detection_count=summary.missing_detection_count,
        mean_absolute_distance_error_m=summary.mean_absolute_distance_error_m,
        median_absolute_distance_error_m=summary.median_absolute_distance_error_m,
        root_mean_squared_distance_error_m=summary.root_mean_squared_distance_error_m,
        p95_absolute_distance_error_m=summary.p95_absolute_distance_error_m,
        mean_absolute_angle_error_deg=summary.mean_absolute_angle_error_deg,
        median_absolute_angle_error_deg=summary.median_absolute_angle_error_deg,
        percent_within_0_50_m=summary.percent_within_0_50_m,
        percent_within_1_00_m=summary.percent_within_1_00_m,
        detection_success_rate=summary.detection_success_rate,
        stationary_distance_jitter_m=summary.stationary_distance_jitter_m,
        stationary_angle_jitter_deg=summary.stationary_angle_jitter_deg,
        average_fps=summary.average_fps,
        p05_fps=summary.p05_fps,
        average_latency_ms=summary.average_latency_ms,
        p95_latency_ms=summary.p95_latency_ms,
        started_at=summary.started_at,
        ended_at=summary.ended_at,
    )


def _benchmark_session_response(session: BenchmarkSession) -> BenchmarkSessionResponse:
    return BenchmarkSessionResponse(
        session_id=session.session_id,
        state=str(session.state),
        test_case=_benchmark_test_case_response(session.test_case),
        summary=_benchmark_summary_response(session),
        samples=[_benchmark_sample_response(sample) for sample in session.samples],
        warnings=list(session.warnings),
    )


def _calibration_profile_response(profile: CalibrationProfile) -> CalibrationProfileResponse:
    return CalibrationProfileResponse(
        profile_id=profile.profile_id,
        profile_name=profile.profile_name,
        profile_type=str(profile.profile_type),
        camera_index=profile.camera_index,
        camera_resolution={
            "width": profile.camera_resolution.width,
            "height": profile.camera_resolution.height,
        },
        real_face_width_m=profile.real_face_width_m,
        reference_distance_m=profile.reference_distance_m,
        focal_length_px=profile.focal_length_px,
        principal_point={"x": profile.principal_point.x, "y": profile.principal_point.y},
        accepted_samples=profile.accepted_samples,
        rejected_samples=profile.rejected_samples,
        median_face_width_px=profile.median_face_width_px,
        face_width_stddev_px=profile.face_width_stddev_px,
        quality_score=profile.quality_score,
        created_timestamp=profile.created_timestamp,
        updated_timestamp=profile.updated_timestamp,
    )


def _active_calibration_response(
    active_profile: ActiveCalibrationProfile | None,
) -> ActiveCalibrationProfileResponse | None:
    if active_profile is None:
        return None
    return ActiveCalibrationProfileResponse(
        profile=_calibration_profile_response(active_profile.profile),
        effective_focal_length_px=active_profile.effective_focal_length_px,
        scaled_from_native_resolution=active_profile.scaled_from_native_resolution,
    )


def _calibration_status_response() -> CalibrationSessionStatusResponse:
    latest_result = processing_service.status().latest_result
    calibration_manager.ingest_detection_result(latest_result)
    status = calibration_manager.status()
    return CalibrationSessionStatusResponse(
        state=str(status.state),
        accepted_samples=status.accepted_samples,
        rejected_samples=status.rejected_samples,
        latest_rejection_reason=(
            None if status.latest_rejection_reason is None else str(status.latest_rejection_reason)
        ),
        can_complete=status.can_complete,
        required_valid_samples=(
            None if status.config is None else status.config.required_valid_samples
        ),
    )


def _current_camera_resolution(request: CalibrationStartRequest) -> CameraResolution:
    camera_status = camera_manager.status()
    width = (
        request.frame_width_px or camera_status.latest_frame_width or camera_status.requested_width
    )
    height = (
        request.frame_height_px
        or camera_status.latest_frame_height
        or camera_status.requested_height
    )
    if width is None or height is None:
        raise HTTPException(
            status_code=400,
            detail="camera resolution is required when no camera frame is available",
        )
    return CameraResolution(width=int(width), height=int(height))


def _current_camera_index(request_index: int | None) -> int:
    camera_status = camera_manager.status()
    if request_index is not None:
        return request_index
    return camera_status.selected_index or 0


def _active_profile_for_current_resolution() -> ActiveCalibrationProfile | None:
    camera_status = camera_manager.status()
    width = camera_status.latest_frame_width or camera_status.requested_width or 640
    height = camera_status.latest_frame_height or camera_status.requested_height or 480
    resolution = CameraResolution(width=width, height=height)
    active = calibration_manager.active_profile(resolution)
    if active is not None:
        return active
    return _builtin_generic_profile(
        resolution=resolution,
        camera_index=camera_status.selected_index or 0,
    )


def _builtin_generic_profile(
    *,
    resolution: CameraResolution,
    camera_index: int,
) -> ActiveCalibrationProfile:
    horizontal_fov_rad = math.radians(settings.generic_horizontal_fov_degrees)
    focal_length_px = resolution.width / (2.0 * math.tan(horizontal_fov_rad / 2.0))
    assumed_face_width_px_at_one_metre = focal_length_px * settings.generic_face_width_m
    profile = CalibrationProfile(
        profile_id=BUILTIN_GENERIC_PROFILE_ID,
        profile_name="Built-in generic camera model",
        profile_type=CalibrationProfileType.generic,
        camera_index=camera_index,
        camera_resolution=resolution,
        real_face_width_m=settings.generic_face_width_m,
        reference_distance_m=1.0,
        focal_length_px=focal_length_px,
        principal_point=PrincipalPoint(
            x=resolution.width / 2.0,
            y=resolution.height / 2.0,
        ),
        accepted_samples=0,
        rejected_samples=0,
        median_face_width_px=assumed_face_width_px_at_one_metre,
        face_width_stddev_px=0.0,
        quality_score=settings.generic_calibration_quality,
        created_timestamp=BUILTIN_GENERIC_PROFILE_TIMESTAMP,
        updated_timestamp=BUILTIN_GENERIC_PROFILE_TIMESTAMP,
    )
    return ActiveCalibrationProfile(
        profile=profile,
        effective_focal_length_px=focal_length_px,
        scaled_from_native_resolution=False,
    )


@app.get("/api/cameras", response_model=CameraListResponse)
async def list_cameras() -> CameraListResponse:
    cameras = [
        CameraInfo(
            index=item.index,
            available=item.available,
            backend_name=item.backend_name,
            error=item.error,
        )
        for item in camera_manager.list_cameras()
    ]
    return CameraListResponse(cameras=cameras)


@app.post("/api/camera/start", response_model=CameraStatusResponse)
async def start_camera(request: CameraStartRequest) -> CameraStatusResponse:
    camera_manager.start(
        CameraConfig(
            index=request.index, width=request.width, height=request.height, fps=request.fps
        )
    )
    return _camera_status_response()


@app.post("/api/camera/stop", response_model=CameraStatusResponse)
async def stop_camera() -> CameraStatusResponse:
    camera_manager.stop()
    return _camera_status_response()


@app.post("/api/camera/browser/start", response_model=CameraStatusResponse)
async def start_browser_camera(request: CameraStartRequest) -> CameraStatusResponse:
    camera_manager.start_browser(
        CameraConfig(
            index=-1,
            width=request.width,
            height=request.height,
            fps=request.fps,
        )
    )
    return _camera_status_response()


@app.post("/api/camera/browser/frame", status_code=204)
async def ingest_browser_camera_frame(request: Request) -> Response:
    content_type = request.headers.get("content-type", "").split(";", maxsplit=1)[0].lower()
    if content_type not in {"image/jpeg", "image/jpg"}:
        raise HTTPException(
            status_code=415,
            detail={"code": "browser_frame_media_type_invalid", "expected": "image/jpeg"},
        )

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_size = int(content_length)
        except ValueError:
            declared_size = settings.browser_camera_max_frame_bytes + 1
        if declared_size > settings.browser_camera_max_frame_bytes:
            raise HTTPException(
                status_code=413,
                detail={"code": "browser_frame_too_large"},
            )

    payload = await request.body()
    if len(payload) > settings.browser_camera_max_frame_bytes:
        raise HTTPException(
            status_code=413,
            detail={"code": "browser_frame_too_large"},
        )
    try:
        camera_manager.ingest_browser_jpeg(payload)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": str(exc)},
        ) from exc
    return Response(status_code=204)


@app.post("/api/camera/browser/stop", response_model=CameraStatusResponse)
async def stop_browser_camera() -> CameraStatusResponse:
    camera_manager.stop_browser()
    return _camera_status_response()


@app.post("/api/camera/restart", response_model=CameraStatusResponse)
async def restart_camera(request: CameraStartRequest) -> CameraStatusResponse:
    camera_manager.restart(
        CameraConfig(
            index=request.index, width=request.width, height=request.height, fps=request.fps
        )
    )
    return _camera_status_response()


@app.get("/api/camera/status", response_model=CameraStatusResponse)
async def camera_status() -> CameraStatusResponse:
    return _camera_status_response()


@app.get("/api/detector/status", response_model=ProcessingStatusResponse)
async def detector_status() -> ProcessingStatusResponse:
    status = processing_service.status()
    result = status.latest_result
    faces = [] if result is None else [_face_detection_response(face) for face in result.faces]
    selected = (
        None
        if result is None or result.selected_face is None
        else _face_detection_response(result.selected_face)
    )
    return ProcessingStatusResponse(
        state=status.state,
        camera_state=status.camera_state,
        detector_loaded=status.detector_loaded,
        last_error=status.last_error,
        processed_frame_count=status.processed_frame_count,
        last_frame_sequence=status.last_frame_sequence,
        metrics=DetectorMetricsResponse.model_validate(status.metrics.__dict__),
        faces=faces,
        selected_face=selected,
        frame_interval=status.frame_interval,
        dropped_frames=status.dropped_frames,
    )


@app.get("/api/pose/status", response_model=PoseStatusResponse)
async def pose_status() -> PoseStatusResponse:
    status = pose_service.status()
    latest_pose = status["latest_pose"]
    return PoseStatusResponse(
        state=status["state"],
        estimator_loaded=status["estimator_loaded"],
        every_n_frames=status["every_n_frames"],
        processed_frames=status["processed_frames"],
        last_frame_sequence=status["last_frame_sequence"],
        latest_pose=None if latest_pose is None else _head_pose_response(latest_pose),
    )


@app.get("/api/measurement/status", response_model=MeasurementStatusResponse)
async def measurement_status() -> MeasurementStatusResponse:
    measurement, _, _ = _latest_measurement_context()
    return _measurement_response(measurement)


@app.get("/api/metrics/current", response_model=MetricsSnapshotResponse)
async def metrics_current() -> MetricsSnapshotResponse:
    return _metrics_snapshot()


@app.get("/api/settings", response_model=SettingsResponse)
async def get_runtime_settings() -> SettingsResponse:
    return _settings_response()


@app.patch("/api/settings", response_model=SettingsResponse)
async def patch_runtime_settings(request: SettingsPatchRequest) -> SettingsResponse:
    previous = runtime_settings.snapshot()
    mode = None
    if request.active_mode is not None:
        try:
            mode = ProcessingMode(request.active_mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid active_mode") from exc
    current = runtime_settings.update(
        RuntimeSettingsPatch(
            active_mode=mode,
            jpeg_quality=request.jpeg_quality,
            metrics_update_hz=request.metrics_update_hz,
            mjpeg_max_fps=request.mjpeg_max_fps,
            yaw_correction_enabled=request.yaw_correction_enabled,
        )
    )
    if current.active_mode != previous.active_mode:
        mode_controller.set_mode(current.active_mode, current)
    elif current.active_mode != ProcessingMode.adaptive:
        mode_controller.refresh_fixed_mode(current)
    measurement_service.update_settings(
        MeasurementSettings(
            yaw_correction_enabled=current.yaw_correction_enabled,
            min_pose_confidence=settings.min_pose_confidence,
            max_safe_abs_yaw_rad=math.radians(settings.max_safe_abs_yaw_degrees),
            median_window_size=settings.measurement_median_window_size,
            mad_window_size=settings.measurement_mad_window_size,
            mad_threshold=settings.measurement_mad_threshold,
            ema_alpha=settings.measurement_ema_alpha,
            enable_kalman_filter=settings.measurement_enable_kalman_filter,
            max_distance_rate_m_s=settings.measurement_max_distance_rate_m_s,
            max_angle_rate_rad_s=math.radians(settings.measurement_max_angle_rate_deg_s),
            stale_hold_seconds=settings.measurement_stale_hold_seconds,
            stale_clear_seconds=settings.measurement_stale_clear_seconds,
            min_uncertainty_m=settings.measurement_min_uncertainty_m,
        )
    )
    return _settings_response()


@app.post("/api/benchmark/start", response_model=BenchmarkSessionResponse)
async def benchmark_start(request: BenchmarkStartRequest) -> BenchmarkSessionResponse:
    if request.simulation_mode:
        raise HTTPException(
            status_code=400,
            detail="simulation_mode is UI-only and cannot be mixed with real benchmark results",
        )
    try:
        test_case = BenchmarkTestCase(
            ground_truth_distance_m=request.ground_truth_distance_m,
            ground_truth_lateral_offset_m=request.ground_truth_lateral_offset_m,
            ground_truth_angle_deg=ground_truth_angle_deg(
                request.ground_truth_distance_m,
                request.ground_truth_lateral_offset_m,
            ),
            lighting_label=request.lighting_label,
            pose_label=request.pose_label,
            selected_mode=request.selected_mode,
            calibration_profile_id=request.calibration_profile_id,
            duration_seconds=request.duration_seconds,
            notes=request.notes,
            simulation_mode=False,
            save_snapshots=request.save_snapshots,
        )
        session = benchmark_service.start(test_case)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _benchmark_session_response(session)


@app.post("/api/benchmark/stop", response_model=BenchmarkSessionResponse)
async def benchmark_stop() -> BenchmarkSessionResponse:
    return _benchmark_session_response(benchmark_service.stop())


@app.post("/api/benchmark/reset", response_model=BenchmarkSessionResponse)
async def benchmark_reset() -> BenchmarkSessionResponse:
    return _benchmark_session_response(benchmark_service.reset())


@app.get("/api/benchmark/session", response_model=BenchmarkSessionResponse)
async def benchmark_session() -> BenchmarkSessionResponse:
    return _benchmark_session_response(benchmark_service.session())


@app.get("/api/benchmark/summary", response_model=BenchmarkSummaryResponse)
async def benchmark_summary() -> BenchmarkSummaryResponse:
    return _benchmark_summary_response(benchmark_service.session())


@app.get("/api/benchmark/export.json")
async def benchmark_export_json() -> Response:
    try:
        content = benchmark_service.export_json()
    except Exception as exc:
        logger.exception("benchmark_json_export_failed")
        raise HTTPException(
            status_code=503,
            detail={"code": "benchmark_export_failed", "format": "json"},
        ) from exc
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=monorange_benchmark.json"},
    )


@app.get("/api/benchmark/export.csv")
async def benchmark_export_csv() -> Response:
    try:
        content = benchmark_service.export_csv()
    except Exception as exc:
        logger.exception("benchmark_csv_export_failed")
        raise HTTPException(
            status_code=503,
            detail={"code": "benchmark_export_failed", "format": "csv"},
        ) from exc
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=monorange_benchmark.csv"},
    )


@app.get("/api/stream/mjpeg")
async def mjpeg_stream(request: Request) -> StreamingResponse:
    return StreamingResponse(
        _mjpeg_frame_generator(request),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/api/snapshot.jpg")
async def snapshot_jpeg() -> Response:
    snapshot = camera_manager.latest_frame()
    if snapshot is None:
        raise HTTPException(
            status_code=409,
            detail={"code": "snapshot_unavailable", "reason": "no_camera_frame"},
        )

    current_settings = runtime_settings.snapshot()
    scheduler_status = mode_controller.status()
    measurement, selected_face, _ = _latest_measurement_context()
    camera_status = camera_manager.status()
    processing_status = processing_service.status()
    render_snapshot = render_stats.record(
        sequence=snapshot.sequence,
        timestamp=snapshot.timestamp,
    )
    annotated = render_annotated_frame(
        snapshot.frame,
        AnnotationOverlay(
            selected_face=selected_face,
            measurement=measurement,
            processing_mode=str(current_settings.active_mode),
            camera_fps=camera_status.camera_fps,
            detector_fps=processing_status.metrics.detector_fps,
            rendered_fps=render_snapshot.rendered_fps,
        ),
    )
    payload = encode_jpeg(annotated, quality=scheduler_status.parameters.jpeg_quality)
    if payload is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "snapshot_export_failed", "reason": "jpeg_encoding_failed"},
        )

    exported_at = datetime.now(UTC)
    file_stamp = exported_at.strftime("%Y%m%dT%H%M%SZ")
    return Response(
        content=payload,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": (f'attachment; filename="monorange-snapshot-{file_stamp}.jpg"'),
            "X-MonoRange-Timestamp": exported_at.isoformat(),
        },
    )


@app.websocket("/ws")
@app.websocket("/ws/metrics")
async def websocket_metrics(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        while True:
            scheduler_status = mode_controller.status()
            await websocket.send_json(_metrics_snapshot().model_dump(mode="json"))
            await asyncio.sleep(1.0 / scheduler_status.parameters.metric_publish_hz)
    except WebSocketDisconnect:
        logger.info("metrics_websocket_disconnected")
    except RuntimeError:
        logger.info("metrics_websocket_closed")


async def _mjpeg_frame_generator(request: Request):
    boundary = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
    while not await request.is_disconnected():
        current_settings = runtime_settings.snapshot()
        scheduler_status = mode_controller.status()
        snapshot = camera_manager.latest_frame()
        if snapshot is None:
            frame = np.zeros((360, 640, 3), dtype=np.uint8)
            sequence = render_stats.snapshot().last_rendered_sequence or 0
            timestamp = time.monotonic()
        else:
            frame = snapshot.frame
            sequence = snapshot.sequence
            timestamp = snapshot.timestamp

        measurement, selected_face, _ = _latest_measurement_context()
        camera_status = camera_manager.status()
        processing_status = processing_service.status()
        render_snapshot = render_stats.record(sequence=sequence, timestamp=timestamp)
        annotated = render_annotated_frame(
            frame,
            AnnotationOverlay(
                selected_face=selected_face,
                measurement=measurement,
                processing_mode=str(current_settings.active_mode),
                camera_fps=camera_status.camera_fps,
                detector_fps=processing_status.metrics.detector_fps,
                rendered_fps=render_snapshot.rendered_fps,
            ),
        )
        payload = encode_jpeg(annotated, quality=scheduler_status.parameters.jpeg_quality)
        if payload is not None:
            yield boundary + payload + b"\r\n"
        await asyncio.sleep(1.0 / scheduler_status.parameters.annotation_fps)


@app.post("/api/calibration/start", response_model=CalibrationSessionStatusResponse)
async def calibration_start(request: CalibrationStartRequest) -> CalibrationSessionStatusResponse:
    resolution = _current_camera_resolution(request)
    try:
        profile_type = CalibrationProfileType(request.profile_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid profile_type") from exc
    principal_point = PrincipalPoint(
        x=(
            request.principal_point_x_px
            if request.principal_point_x_px is not None
            else resolution.width / 2.0
        ),
        y=(
            request.principal_point_y_px
            if request.principal_point_y_px is not None
            else resolution.height / 2.0
        ),
    )
    try:
        calibration_manager.start_session(
            CalibrationSessionConfig(
                profile_name=request.profile_name,
                profile_type=profile_type,
                camera_index=_current_camera_index(request.camera_index),
                camera_resolution=resolution,
                real_face_width_m=request.face_width_m,
                reference_distance_m=request.known_distance_m,
                principal_point=principal_point,
                required_valid_samples=request.required_valid_samples,
                min_confidence=request.min_confidence,
                min_face_width_px=request.min_face_width_px,
                max_abs_yaw_rad=request.max_abs_yaw_rad,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _calibration_status_response()


@app.get("/api/calibration/status", response_model=CalibrationSessionStatusResponse)
async def calibration_status() -> CalibrationSessionStatusResponse:
    return _calibration_status_response()


@app.post("/api/calibration/cancel", response_model=CalibrationSessionStatusResponse)
async def calibration_cancel() -> CalibrationSessionStatusResponse:
    calibration_manager.cancel_session()
    return _calibration_status_response()


@app.post("/api/calibration/complete", response_model=CalibrationCompleteResponse)
async def calibration_complete() -> CalibrationCompleteResponse:
    calibration_manager.ingest_detection_result(processing_service.status().latest_result)
    result = calibration_manager.complete_session()
    return CalibrationCompleteResponse(
        completed=result.completed,
        reason=result.reason,
        profile=None if result.profile is None else _calibration_profile_response(result.profile),
    )


@app.get("/api/calibration/profiles", response_model=CalibrationProfilesResponse)
async def calibration_profiles() -> CalibrationProfilesResponse:
    profiles = calibration_manager.list_profiles()
    storage = calibration_manager.storage_status()
    camera_status = camera_manager.status()
    width = camera_status.latest_frame_width or camera_status.requested_width or 640
    height = camera_status.latest_frame_height or camera_status.requested_height or 480
    generic = _builtin_generic_profile(
        resolution=CameraResolution(width=width, height=height),
        camera_index=camera_status.selected_index or 0,
    ).profile
    return CalibrationProfilesResponse(
        profiles=[
            _calibration_profile_response(generic),
            *[_calibration_profile_response(profile) for profile in profiles],
        ],
        storage_state=storage.state,
        warning=storage.warning,
        quarantined_path=storage.quarantined_path,
    )


@app.post(
    "/api/calibration/profiles/{profile_id}/activate",
    response_model=CalibrationActivateResponse,
)
async def calibration_activate(profile_id: str) -> CalibrationActivateResponse:
    if profile_id == BUILTIN_GENERIC_PROFILE_ID:
        calibration_manager.activate_generic_profile()
        activated = True
    else:
        activated = calibration_manager.activate_profile(profile_id)
    if not activated:
        raise HTTPException(status_code=404, detail="calibration profile not found")
    return CalibrationActivateResponse(
        activated=True,
        active_profile=_active_calibration_response(_active_profile_for_current_resolution()),
    )


@app.delete("/api/calibration/profiles/{profile_id}", response_model=DeleteResponse)
async def calibration_delete(profile_id: str) -> DeleteResponse:
    if profile_id == BUILTIN_GENERIC_PROFILE_ID:
        raise HTTPException(status_code=400, detail="built-in generic profile cannot be deleted")
    deleted = calibration_manager.delete_profile(profile_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="calibration profile not found")
    return DeleteResponse(deleted=True)


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.is_dir():
    assets_dir = frontend_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/", include_in_schema=False, response_class=FileResponse)
    async def frontend_index() -> FileResponse:
        return FileResponse(frontend_dist / "index.html")
else:
    logger.info("frontend_bundle_missing path=%s", frontend_dist)
