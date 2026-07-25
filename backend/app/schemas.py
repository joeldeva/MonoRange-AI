from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    ok: bool
    app_name: str
    version: str
    environment: str


class VersionResponse(BaseModel):
    name: str
    version: str


class CameraInfo(BaseModel):
    index: int
    available: bool
    backend_name: str | None
    error: str | None = None


class CameraListResponse(BaseModel):
    cameras: list[CameraInfo]


class CameraStartRequest(BaseModel):
    index: int = 0
    width: int | None = None
    height: int | None = None
    fps: float | None = None


class CameraStatusResponse(BaseModel):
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
    buffered_frame_count: int
    consecutive_failures: int


class FaceKeypointResponse(BaseModel):
    name: str
    x: float
    y: float


class FaceDetectionResponse(BaseModel):
    x: float
    y: float
    width: float
    height: float
    center_x: float
    center_y: float
    confidence: float
    timestamp: float
    frame_width: int
    frame_height: int
    keypoints: list[FaceKeypointResponse]
    track_id: int | None
    yaw_rad: float | None = None


class DetectorMetricsResponse(BaseModel):
    inference_time_ms: float
    detector_fps: float
    success_rate: float
    detected_faces: int
    processed_frames: int
    successful_frames: int


class ProcessingStatusResponse(BaseModel):
    state: str
    camera_state: str
    detector_loaded: bool
    last_error: str | None
    processed_frame_count: int
    last_frame_sequence: int | None
    metrics: DetectorMetricsResponse
    faces: list[FaceDetectionResponse]
    selected_face: FaceDetectionResponse | None
    frame_interval: int
    dropped_frames: int


class CalibrationStartRequest(BaseModel):
    profile_name: str = Field(min_length=1)
    profile_type: str = "personalised"
    known_distance_m: float = Field(gt=0)
    face_width_m: float = Field(gt=0)
    camera_index: int | None = None
    frame_width_px: int | None = Field(default=None, gt=0)
    frame_height_px: int | None = Field(default=None, gt=0)
    principal_point_x_px: float | None = None
    principal_point_y_px: float | None = None
    required_valid_samples: int = Field(default=60, gt=0)
    min_confidence: float = Field(default=0.7, ge=0, le=1)
    min_face_width_px: float = Field(default=20.0, gt=0)
    max_abs_yaw_rad: float | None = Field(default=None, gt=0)


class CalibrationSessionStatusResponse(BaseModel):
    state: str
    accepted_samples: int
    rejected_samples: int
    latest_rejection_reason: str | None
    can_complete: bool
    required_valid_samples: int | None


class CalibrationProfileResponse(BaseModel):
    profile_id: str
    profile_name: str
    profile_type: str
    camera_index: int
    camera_resolution: dict[str, int]
    real_face_width_m: float
    reference_distance_m: float
    focal_length_px: float
    principal_point: dict[str, float]
    accepted_samples: int
    rejected_samples: int
    median_face_width_px: float
    face_width_stddev_px: float
    quality_score: float
    created_timestamp: str
    updated_timestamp: str


class CalibrationCompleteResponse(BaseModel):
    completed: bool
    reason: str | None
    profile: CalibrationProfileResponse | None


class CalibrationProfilesResponse(BaseModel):
    profiles: list[CalibrationProfileResponse]
    storage_state: str
    warning: str | None
    quarantined_path: str | None


class ActiveCalibrationProfileResponse(BaseModel):
    profile: CalibrationProfileResponse
    effective_focal_length_px: float
    scaled_from_native_resolution: bool


class CalibrationActivateResponse(BaseModel):
    activated: bool
    active_profile: ActiveCalibrationProfileResponse | None


class DeleteResponse(BaseModel):
    deleted: bool


class HeadPoseResponse(BaseModel):
    yaw_rad: float | None
    pitch_rad: float | None
    roll_rad: float | None
    confidence: float
    valid: bool
    rejection_reason: str
    timestamp: float
    frame_width: int
    frame_height: int


class PoseStatusResponse(BaseModel):
    state: str
    estimator_loaded: bool
    every_n_frames: int
    processed_frames: int
    last_frame_sequence: int | None
    latest_pose: HeadPoseResponse | None


class MeasurementStatusResponse(BaseModel):
    raw_distance_m: float | None
    filtered_distance_m: float | None
    yaw_corrected_distance_m: float | None
    angle_rad: float | None
    filtered_angle_rad: float | None
    angle_deg: float | None
    filtered_angle_deg: float | None
    lateral_offset_m: float | None
    correction_applied: bool
    correction_skip_reason: str
    guidance_state: str
    quality_score: float
    likely_lower_distance_m: float | None
    likely_upper_distance_m: float | None
    stability_state: str
    active_warnings: list[str]
    latest_detection_age_s: float | None
    valid: bool
    rejection_reason: str | None
    yaw_rad: float | None
    pose_confidence: float | None


class SchedulerParametersResponse(BaseModel):
    detector_frame_interval: int
    landmark_frame_interval: int
    annotation_fps: float
    metric_publish_hz: float
    jpeg_quality: int


class SchedulerStatusResponse(BaseModel):
    enabled: bool
    policy: str
    parameters: SchedulerParametersResponse
    last_decision: str
    reason: str
    time_since_last_change_s: float


class SettingsResponse(BaseModel):
    active_mode: str
    jpeg_quality: int
    metrics_update_hz: float
    mjpeg_max_fps: float
    yaw_correction_enabled: bool
    scheduler: SchedulerStatusResponse


class SettingsPatchRequest(BaseModel):
    active_mode: str | None = None
    jpeg_quality: int | None = Field(default=None, ge=30, le=95)
    metrics_update_hz: float | None = Field(default=None, ge=1.0, le=30.0)
    mjpeg_max_fps: float | None = Field(default=None, ge=1.0, le=30.0)
    yaw_correction_enabled: bool | None = None


class SystemMetricsResponse(BaseModel):
    cpu_percent: float
    memory_rss_mb: float


class FrameQualityResponse(BaseModel):
    valid: bool
    mean_luminance: float | None
    contrast: float | None
    subject_luminance: float | None
    background_luminance: float | None
    warnings: list[str]
    reason: str | None


class MetricsSnapshotResponse(BaseModel):
    camera_status: CameraStatusResponse
    face_status: str
    face_count: int
    selected_face: FaceDetectionResponse | None
    measurement: MeasurementStatusResponse
    pose: HeadPoseResponse | None
    processing_state: str
    camera_fps: float
    detector_fps: float
    rendered_fps: float
    inference_latency_ms: float
    end_to_end_latency_ms: float | None
    dropped_frames: int
    system: SystemMetricsResponse
    frame_quality: FrameQualityResponse
    active_calibration_profile: ActiveCalibrationProfileResponse | None
    active_mode: str
    scheduler: SchedulerStatusResponse
    warnings: list[str]
    timestamp: float


class BenchmarkStartRequest(BaseModel):
    ground_truth_distance_m: float = Field(gt=0)
    ground_truth_lateral_offset_m: float
    lighting_label: str = Field(min_length=1)
    pose_label: str = Field(min_length=1)
    selected_mode: str
    calibration_profile_id: str | None = None
    duration_seconds: float = Field(gt=0, le=3600)
    notes: str = ""
    simulation_mode: bool = False
    save_snapshots: bool = False


class BenchmarkTestCaseResponse(BaseModel):
    ground_truth_distance_m: float
    ground_truth_lateral_offset_m: float
    ground_truth_angle_deg: float
    lighting_label: str
    pose_label: str
    selected_mode: str
    calibration_profile_id: str | None
    duration_seconds: float
    notes: str
    simulation_mode: bool
    save_snapshots: bool


class BenchmarkSampleResponse(BaseModel):
    timestamp: float
    elapsed_seconds: float
    valid: bool
    raw_distance_m: float | None
    filtered_distance_m: float | None
    raw_angle_deg: float | None
    filtered_angle_deg: float | None
    lateral_offset_m: float | None
    camera_fps: float
    detector_fps: float
    latency_ms: float | None
    confidence: float | None
    yaw_rad: float | None
    warnings: list[str]
    missing_detection: bool
    snapshot_path: str | None


class BenchmarkSummaryResponse(BaseModel):
    session_id: str
    state: str
    test_case: BenchmarkTestCaseResponse | None
    sample_count: int
    valid_sample_count: int
    invalid_sample_count: int
    missing_detection_count: int
    mean_absolute_distance_error_m: float | None
    median_absolute_distance_error_m: float | None
    root_mean_squared_distance_error_m: float | None
    p95_absolute_distance_error_m: float | None
    mean_absolute_angle_error_deg: float | None
    median_absolute_angle_error_deg: float | None
    percent_within_0_50_m: float | None
    percent_within_1_00_m: float | None
    detection_success_rate: float | None
    stationary_distance_jitter_m: float | None
    stationary_angle_jitter_deg: float | None
    average_fps: float | None
    p05_fps: float | None
    average_latency_ms: float | None
    p95_latency_ms: float | None
    started_at: str | None
    ended_at: str | None


class BenchmarkSessionResponse(BaseModel):
    session_id: str
    state: str
    test_case: BenchmarkTestCaseResponse | None
    summary: BenchmarkSummaryResponse
    samples: list[BenchmarkSampleResponse]
    warnings: list[str]
