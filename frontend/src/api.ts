const savedBackendUrlKey = 'monorange.backendUrl';

function normaliseBackendUrl(value: string | null): string {
  if (!value) {
    return '';
  }
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return '';
    }
    return parsed.origin;
  } catch {
    return '';
  }
}

function resolveBackendFromUrl(): string {
  const params = new URLSearchParams(window.location.search);
  const fromUrl = normaliseBackendUrl(params.get('backend') ?? params.get('backendUrl'));
  if (fromUrl) {
    window.localStorage.setItem(savedBackendUrlKey, fromUrl);
  }
  return fromUrl;
}

const backendFromUrl = resolveBackendFromUrl();
const savedBackendUrl = normaliseBackendUrl(window.localStorage.getItem(savedBackendUrlKey));
const configuredRestBaseUrl = normaliseBackendUrl(import.meta.env.VITE_REST_API_BASE_URL ?? null);
export const REST_API_BASE_URL = backendFromUrl || configuredRestBaseUrl || savedBackendUrl;

function wsUrlFromRestBaseUrl(restBaseUrl: string): string {
  if (!restBaseUrl) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${protocol}//${window.location.host}/ws/metrics`;
  }
  const parsed = new URL(restBaseUrl);
  parsed.protocol = parsed.protocol === 'https:' ? 'wss:' : 'ws:';
  parsed.pathname = '/ws/metrics';
  parsed.search = '';
  parsed.hash = '';
  return parsed.toString();
}

export const WS_URL =
  import.meta.env.VITE_WS_URL ?? wsUrlFromRestBaseUrl(REST_API_BASE_URL);

export const MJPEG_STREAM_URL =
  import.meta.env.VITE_MJPEG_STREAM_URL ??
  (REST_API_BASE_URL ? `${REST_API_BASE_URL}/api/stream/mjpeg` : '/api/stream/mjpeg');

export const SNAPSHOT_URL = `${REST_API_BASE_URL}/api/snapshot.jpg`;

export interface BackendHealth {
  ok: boolean;
  app_name: string;
  version: string;
  environment: string;
}

export interface CameraInfo {
  index: number;
  available: boolean;
  backend_name: string | null;
  error: string | null;
}

export interface CameraListResponse {
  cameras: CameraInfo[];
}

export interface CameraStartRequest {
  index: number;
  width?: number | null;
  height?: number | null;
  fps?: number | null;
}

export interface CameraStatusResponse {
  state: string;
  selected_index: number | null;
  requested_width: number | null;
  requested_height: number | null;
  requested_fps: number | null;
  captured_frame_count: number;
  camera_fps: number;
  capture_failures: number;
  latest_frame_timestamp: number | null;
  latest_frame_width: number | null;
  latest_frame_height: number | null;
  backend_name: string | null;
  last_error: string | null;
  thread_alive: boolean;
  buffered_frame_count: number;
  consecutive_failures: number;
}

export interface FaceKeypointResponse {
  name: string;
  x: number;
  y: number;
}

export interface FaceDetectionResponse {
  x: number;
  y: number;
  width: number;
  height: number;
  center_x: number;
  center_y: number;
  confidence: number;
  timestamp: number;
  frame_width: number;
  frame_height: number;
  keypoints: FaceKeypointResponse[];
  track_id: number | null;
}

export interface DetectorMetricsResponse {
  inference_time_ms: number;
  detector_fps: number;
  success_rate: number;
  detected_faces: number;
  processed_frames: number;
  successful_frames: number;
}

export interface ProcessingStatusResponse {
  state: string;
  camera_state: string;
  detector_loaded: boolean;
  last_error: string | null;
  processed_frame_count: number;
  last_frame_sequence: number | null;
  metrics: DetectorMetricsResponse;
  faces: FaceDetectionResponse[];
  selected_face: FaceDetectionResponse | null;
  frame_interval: number;
  dropped_frames: number;
}

export interface HeadPoseResponse {
  yaw_rad: number | null;
  pitch_rad: number | null;
  roll_rad: number | null;
  confidence: number;
  valid: boolean;
  rejection_reason: string;
  timestamp: number;
  frame_width: number;
  frame_height: number;
}

export interface PoseStatusResponse {
  state: string;
  estimator_loaded: boolean;
  every_n_frames: number;
  processed_frames: number;
  last_frame_sequence: number | null;
  latest_pose: HeadPoseResponse | null;
}

export interface MeasurementStatusResponse {
  raw_distance_m: number | null;
  filtered_distance_m: number | null;
  yaw_corrected_distance_m: number | null;
  angle_rad: number | null;
  filtered_angle_rad: number | null;
  angle_deg: number | null;
  filtered_angle_deg: number | null;
  lateral_offset_m: number | null;
  correction_applied: boolean;
  correction_skip_reason: string;
  guidance_state: string;
  quality_score: number;
  likely_lower_distance_m: number | null;
  likely_upper_distance_m: number | null;
  stability_state: string;
  active_warnings: string[];
  latest_detection_age_s: number | null;
  valid: boolean;
  rejection_reason: string | null;
  yaw_rad: number | null;
  pose_confidence: number | null;
}

export interface SchedulerParametersResponse {
  detector_frame_interval: number;
  landmark_frame_interval: number;
  annotation_fps: number;
  metric_publish_hz: number;
  jpeg_quality: number;
}

export interface SchedulerStatusResponse {
  enabled: boolean;
  policy: string;
  parameters: SchedulerParametersResponse;
  last_decision: string;
  reason: string;
  time_since_last_change_s: number;
}

export interface MetricsSnapshotResponse {
  camera_status: CameraStatusResponse;
  face_status: string;
  face_count: number;
  selected_face: FaceDetectionResponse | null;
  measurement: MeasurementStatusResponse;
  pose: HeadPoseResponse | null;
  processing_state: string;
  camera_fps: number;
  detector_fps: number;
  rendered_fps: number;
  inference_latency_ms: number;
  end_to_end_latency_ms: number | null;
  dropped_frames: number;
  system: {
    cpu_percent: number;
    memory_rss_mb: number;
  };
  frame_quality: {
    valid: boolean;
    mean_luminance: number | null;
    contrast: number | null;
    subject_luminance: number | null;
    background_luminance: number | null;
    warnings: string[];
    reason: string | null;
  };
  active_calibration_profile: ActiveCalibrationProfileResponse | null;
  active_mode: 'Fast' | 'Balanced' | 'Accurate' | 'Adaptive';
  scheduler: SchedulerStatusResponse;
  warnings: string[];
  timestamp: number;
}

export interface RuntimeSettingsResponse {
  active_mode: 'Fast' | 'Balanced' | 'Accurate' | 'Adaptive';
  jpeg_quality: number;
  metrics_update_hz: number;
  mjpeg_max_fps: number;
  yaw_correction_enabled: boolean;
  scheduler: SchedulerStatusResponse;
}

export interface RuntimeSettingsPatch {
  active_mode?: 'Fast' | 'Balanced' | 'Accurate' | 'Adaptive';
  jpeg_quality?: number;
  metrics_update_hz?: number;
  mjpeg_max_fps?: number;
  yaw_correction_enabled?: boolean;
}

export interface CalibrationStartRequest {
  profile_name: string;
  profile_type?: 'generic' | 'personalised';
  known_distance_m: number;
  face_width_m: number;
  camera_index?: number | null;
  frame_width_px?: number | null;
  frame_height_px?: number | null;
  principal_point_x_px?: number | null;
  principal_point_y_px?: number | null;
  required_valid_samples?: number;
  min_confidence?: number;
  min_face_width_px?: number;
  max_abs_yaw_rad?: number | null;
}

export interface CalibrationSessionStatusResponse {
  state: string;
  accepted_samples: number;
  rejected_samples: number;
  latest_rejection_reason: string | null;
  can_complete: boolean;
  required_valid_samples: number | null;
}

export interface CalibrationProfileResponse {
  profile_id: string;
  profile_name: string;
  profile_type: string;
  camera_index: number;
  camera_resolution: { width: number; height: number };
  real_face_width_m: number;
  reference_distance_m: number;
  focal_length_px: number;
  principal_point: { x: number; y: number };
  accepted_samples: number;
  rejected_samples: number;
  median_face_width_px: number;
  face_width_stddev_px: number;
  quality_score: number;
  created_timestamp: string;
  updated_timestamp: string;
}

export interface CalibrationCompleteResponse {
  completed: boolean;
  reason: string | null;
  profile: CalibrationProfileResponse | null;
}

export interface CalibrationProfilesResponse {
  profiles: CalibrationProfileResponse[];
  storage_state: string;
  warning: string | null;
  quarantined_path: string | null;
}

export interface ActiveCalibrationProfileResponse {
  profile: CalibrationProfileResponse;
  effective_focal_length_px: number;
  scaled_from_native_resolution: boolean;
}

export interface CalibrationActivateResponse {
  activated: boolean;
  active_profile: ActiveCalibrationProfileResponse | null;
}

export interface BenchmarkStartRequest {
  ground_truth_distance_m: number;
  ground_truth_lateral_offset_m: number;
  lighting_label: string;
  pose_label: string;
  selected_mode: 'Fast' | 'Balanced' | 'Accurate' | 'Adaptive';
  calibration_profile_id?: string | null;
  duration_seconds: number;
  notes?: string;
  simulation_mode?: boolean;
  save_snapshots?: boolean;
}

export interface BenchmarkTestCaseResponse extends Required<BenchmarkStartRequest> {
  ground_truth_angle_deg: number;
}

export interface BenchmarkSampleResponse {
  timestamp: number;
  elapsed_seconds: number;
  valid: boolean;
  raw_distance_m: number | null;
  filtered_distance_m: number | null;
  raw_angle_deg: number | null;
  filtered_angle_deg: number | null;
  lateral_offset_m: number | null;
  camera_fps: number;
  detector_fps: number;
  latency_ms: number | null;
  confidence: number | null;
  yaw_rad: number | null;
  warnings: string[];
  missing_detection: boolean;
  snapshot_path: string | null;
}

export interface BenchmarkSummaryResponse {
  session_id: string;
  state: string;
  test_case: BenchmarkTestCaseResponse | null;
  sample_count: number;
  valid_sample_count: number;
  invalid_sample_count: number;
  missing_detection_count: number;
  mean_absolute_distance_error_m: number | null;
  median_absolute_distance_error_m: number | null;
  root_mean_squared_distance_error_m: number | null;
  p95_absolute_distance_error_m: number | null;
  mean_absolute_angle_error_deg: number | null;
  median_absolute_angle_error_deg: number | null;
  percent_within_0_50_m: number | null;
  percent_within_1_00_m: number | null;
  detection_success_rate: number | null;
  stationary_distance_jitter_m: number | null;
  stationary_angle_jitter_deg: number | null;
  average_fps: number | null;
  p05_fps: number | null;
  average_latency_ms: number | null;
  p95_latency_ms: number | null;
  started_at: string | null;
  ended_at: string | null;
}

export interface BenchmarkSessionResponse {
  session_id: string;
  state: string;
  test_case: BenchmarkTestCaseResponse | null;
  summary: BenchmarkSummaryResponse;
  samples: BenchmarkSampleResponse[];
  warnings: string[];
}

export interface BackendMetrics {
  sequence: number;
  camera_connected: boolean;
  frame_width: number;
  frame_height: number;
  detector_fps: number;
  capture_fps: number;
  rendered_fps: number;
  latency_ms: number;
  cpu_percent: number | null;
  memory_rss_mb: number | null;
  dropped_frames: number;
  face_present: boolean;
  confidence: number;
  mode: 'Fast' | 'Balanced' | 'Accurate' | 'Adaptive';
  scheduler: SchedulerStatusResponse;
  warnings: string[];
  status: string;
  detection: {
    yaw_rad: number | null;
  } | null;
  measurement: {
    distance_m: number | null;
    horizontal_angle_deg: number | null;
    lateral_offset_m: number | null;
    valid: boolean;
    reason: string;
  };
}

export const bootstrapMetrics: BackendMetrics = {
  sequence: 0,
  camera_connected: false,
  frame_width: 0,
  frame_height: 0,
  detector_fps: 0,
  capture_fps: 0,
  rendered_fps: 0,
  latency_ms: 0,
  cpu_percent: null,
  memory_rss_mb: null,
  dropped_frames: 0,
  face_present: false,
  confidence: 0,
  mode: 'Balanced',
  scheduler: {
    enabled: false,
    policy: 'balanced',
    parameters: {
      detector_frame_interval: 1,
      landmark_frame_interval: 5,
      annotation_fps: 20,
      metric_publish_hz: 10,
      jpeg_quality: 80,
    },
    last_decision: 'waiting_for_backend',
    reason: 'Backend scheduler status is unavailable.',
    time_since_last_change_s: 0,
  },
  warnings: [],
  status: 'waiting_for_backend',
  detection: null,
  measurement: {
    distance_m: null,
    horizontal_angle_deg: null,
    lateral_offset_m: null,
    valid: false,
    reason: 'backend_unavailable',
  },
};

export async function fetchHealth(): Promise<BackendHealth> {
  const response = await fetch(`${REST_API_BASE_URL}/api/health`);
  if (!response.ok) {
    throw new Error(`Health check failed: ${response.status}`);
  }
  return response.json();
}

export async function listCameras(): Promise<CameraListResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/cameras`);
  if (!response.ok) {
    throw new Error(`Camera listing failed: ${response.status}`);
  }
  return response.json();
}

export async function startCamera(request: CameraStartRequest): Promise<CameraStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/camera/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    throw new Error(`Camera start failed: ${response.status}`);
  }
  return response.json();
}

export async function stopCamera(): Promise<CameraStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/camera/stop`, { method: 'POST' });
  if (!response.ok) {
    throw new Error(`Camera stop failed: ${response.status}`);
  }
  return response.json();
}

export async function startBrowserCamera(
  request: CameraStartRequest,
): Promise<CameraStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/camera/browser/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    throw new Error(`Device camera start failed: ${response.status}`);
  }
  return response.json();
}

export async function uploadBrowserCameraFrame(
  frame: Blob,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${REST_API_BASE_URL}/api/camera/browser/frame`, {
    method: 'POST',
    headers: { 'Content-Type': 'image/jpeg' },
    body: frame,
    cache: 'no-store',
    signal,
  });
  if (!response.ok) {
    throw new Error(`Device camera frame upload failed: ${response.status}`);
  }
}

export async function stopBrowserCamera(): Promise<CameraStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/camera/browser/stop`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(`Device camera stop failed: ${response.status}`);
  }
  return response.json();
}

export async function restartCamera(request: CameraStartRequest): Promise<CameraStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/camera/restart`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    throw new Error(`Camera restart failed: ${response.status}`);
  }
  return response.json();
}

export async function fetchCameraStatus(): Promise<CameraStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/camera/status`);
  if (!response.ok) {
    throw new Error(`Camera status failed: ${response.status}`);
  }
  return response.json();
}

export async function fetchDetectorStatus(): Promise<ProcessingStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/detector/status`);
  if (!response.ok) {
    throw new Error(`Detector status failed: ${response.status}`);
  }
  return response.json();
}

export async function fetchPoseStatus(): Promise<PoseStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/pose/status`);
  if (!response.ok) {
    throw new Error(`Pose status failed: ${response.status}`);
  }
  return response.json();
}

export async function fetchMeasurementStatus(): Promise<MeasurementStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/measurement/status`);
  if (!response.ok) {
    throw new Error(`Measurement status failed: ${response.status}`);
  }
  return response.json();
}

export async function fetchCurrentMetrics(): Promise<MetricsSnapshotResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/metrics/current`);
  if (!response.ok) {
    throw new Error(`Current metrics failed: ${response.status}`);
  }
  return response.json();
}

export async function exportSnapshot(metrics: MetricsSnapshotResponse): Promise<void> {
  const response = await fetch(SNAPSHOT_URL);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Snapshot unavailable (${response.status}): ${detail}`);
  }

  const timestamp = new Date().toISOString();
  const fileStamp = timestamp.replaceAll(':', '-').replaceAll('.', '-');
  const image = await response.blob();
  downloadBlob(image, `monorange-snapshot-${fileStamp}.jpg`);
  downloadBlob(
    new Blob([JSON.stringify({ exported_at: timestamp, metrics }, null, 2)], {
      type: 'application/json',
    }),
    `monorange-snapshot-${fileStamp}-metrics.json`,
  );
}

function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export async function fetchRuntimeSettings(): Promise<RuntimeSettingsResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/settings`);
  if (!response.ok) {
    throw new Error(`Runtime settings failed: ${response.status}`);
  }
  return response.json();
}

export async function patchRuntimeSettings(
  patch: RuntimeSettingsPatch,
): Promise<RuntimeSettingsResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/settings`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  });
  if (!response.ok) {
    throw new Error(`Runtime settings update failed: ${response.status}`);
  }
  return response.json();
}

export async function startCalibration(
  request: CalibrationStartRequest,
): Promise<CalibrationSessionStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/calibration/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    throw new Error(`Calibration start failed: ${response.status}`);
  }
  return response.json();
}

export async function fetchCalibrationStatus(): Promise<CalibrationSessionStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/calibration/status`);
  if (!response.ok) {
    throw new Error(`Calibration status failed: ${response.status}`);
  }
  return response.json();
}

export async function cancelCalibration(): Promise<CalibrationSessionStatusResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/calibration/cancel`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(`Calibration cancel failed: ${response.status}`);
  }
  return response.json();
}

export async function completeCalibration(): Promise<CalibrationCompleteResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/calibration/complete`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error(`Calibration complete failed: ${response.status}`);
  }
  return response.json();
}

export async function listCalibrationProfiles(): Promise<CalibrationProfilesResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/calibration/profiles`);
  if (!response.ok) {
    throw new Error(`Calibration profile listing failed: ${response.status}`);
  }
  return response.json();
}

export async function activateCalibrationProfile(
  profileId: string,
): Promise<CalibrationActivateResponse> {
  const response = await fetch(
    `${REST_API_BASE_URL}/api/calibration/profiles/${profileId}/activate`,
    { method: 'POST' },
  );
  if (!response.ok) {
    throw new Error(`Calibration activation failed: ${response.status}`);
  }
  return response.json();
}

export async function deleteCalibrationProfile(profileId: string): Promise<{ deleted: boolean }> {
  const response = await fetch(`${REST_API_BASE_URL}/api/calibration/profiles/${profileId}`, {
    method: 'DELETE',
  });
  if (!response.ok) {
    throw new Error(`Calibration delete failed: ${response.status}`);
  }
  return response.json();
}

export async function startBenchmarkRun(
  request: BenchmarkStartRequest,
): Promise<BenchmarkSessionResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/benchmark/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    throw new Error(`Benchmark start failed: ${response.status}`);
  }
  return response.json();
}

export async function stopBenchmarkRun(): Promise<BenchmarkSessionResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/benchmark/stop`, { method: 'POST' });
  if (!response.ok) {
    throw new Error(`Benchmark stop failed: ${response.status}`);
  }
  return response.json();
}

export async function resetBenchmarkRun(): Promise<BenchmarkSessionResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/benchmark/reset`, { method: 'POST' });
  if (!response.ok) {
    throw new Error(`Benchmark reset failed: ${response.status}`);
  }
  return response.json();
}

export async function fetchBenchmarkSession(): Promise<BenchmarkSessionResponse> {
  const response = await fetch(`${REST_API_BASE_URL}/api/benchmark/session`);
  if (!response.ok) {
    throw new Error(`Benchmark session failed: ${response.status}`);
  }
  return response.json();
}

export async function exportBenchmarkCsv(): Promise<string> {
  const response = await fetch(`${REST_API_BASE_URL}/api/benchmark/export.csv`);
  if (!response.ok) {
    throw new Error(`Benchmark CSV export failed: ${response.status}`);
  }
  return response.text();
}

export async function exportBenchmarkJson(): Promise<string> {
  const response = await fetch(`${REST_API_BASE_URL}/api/benchmark/export.json`);
  if (!response.ok) {
    throw new Error(`Benchmark JSON export failed: ${response.status}`);
  }
  return response.text();
}
