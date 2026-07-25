from __future__ import annotations

import math
import statistics
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.calibration import ActiveCalibrationProfile
from app.detection import FaceDetection
from app.geometry import GeometryInput, GeometryLimits, estimate_face_geometry
from app.pose import HeadPoseResult


class YawCorrectionSkipReason(StrEnum):
    none = "none"
    disabled = "disabled"
    pose_unavailable = "pose_unavailable"
    low_confidence = "low_confidence"
    yaw_out_of_range = "yaw_out_of_range"
    invalid_pose = "invalid_pose"
    missing_calibration = "missing_calibration"
    invalid_geometry = "invalid_geometry"


class GuidanceState(StrEnum):
    face_forward = "Face forward for best accuracy"
    yaw_active = "Yaw correction active"
    pose_unavailable = "Pose unavailable - using basic estimate"


class StabilityState(StrEnum):
    no_face = "NO_FACE"
    acquiring = "ACQUIRING"
    tracking = "TRACKING"
    unstable = "UNSTABLE"
    lost = "LOST"


class MeasurementWarning(StrEnum):
    no_face = "no_face"
    missing_calibration = "missing_calibration"
    invalid_geometry = "invalid_geometry"
    acquiring = "acquiring"
    unstable = "unstable"
    lost_face = "lost_face"
    stale_measurement = "stale_measurement"
    outlier_rejected = "outlier_rejected"
    rate_limited = "rate_limited"
    low_detector_confidence = "low_detector_confidence"
    generic_calibration = "generic_calibration"
    scaled_calibration = "scaled_calibration"
    face_near_frame_boundary = "face_near_frame_boundary"
    face_too_small = "face_too_small"
    face_too_close = "face_too_close"
    high_yaw = "high_yaw"
    distance_jitter = "distance_jitter"
    angle_jitter = "angle_jitter"
    yaw_correction_skipped = "yaw_correction_skipped"


@dataclass(frozen=True)
class MeasurementSettings:
    yaw_correction_enabled: bool = True
    min_pose_confidence: float = 0.5
    max_safe_abs_yaw_rad: float = math.radians(35)
    real_face_width_m: float = 0.145
    distance_limits: GeometryLimits = GeometryLimits(min_distance_m=0.1, max_distance_m=10.0)
    median_window_size: int = 5
    mad_window_size: int = 9
    mad_threshold: float = 3.5
    ema_alpha: float = 0.30
    enable_kalman_filter: bool = False
    kalman_process_variance: float = 0.04
    kalman_measurement_variance: float = 0.09
    max_distance_rate_m_s: float = 2.5
    max_angle_rate_rad_s: float = math.radians(90)
    acquiring_valid_samples: int = 3
    stale_hold_seconds: float = 0.75
    stale_clear_seconds: float = 2.0
    min_uncertainty_m: float = 0.05
    min_good_face_width_px: float = 80.0
    max_face_width_ratio: float = 0.65
    boundary_margin_ratio: float = 0.02
    low_confidence_threshold: float = 0.65
    jitter_window_size: int = 12


@dataclass(frozen=True)
class FaceMeasurementResult:
    raw_distance_m: float | None
    filtered_distance_m: float | None
    yaw_corrected_distance_m: float | None
    angle_rad: float | None
    filtered_angle_rad: float | None
    angle_deg: float | None
    filtered_angle_deg: float | None
    lateral_offset_m: float | None
    correction_applied: bool
    correction_skip_reason: YawCorrectionSkipReason
    guidance_state: GuidanceState
    quality_score: float
    likely_lower_distance_m: float | None
    likely_upper_distance_m: float | None
    stability_state: StabilityState
    active_warnings: tuple[MeasurementWarning, ...]
    latest_detection_age_s: float | None
    valid: bool
    rejection_reason: str | None
    yaw_rad: float | None
    pose_confidence: float | None


class YawSmoother:
    def __init__(self, alpha: float = 0.25) -> None:
        self.alpha = min(max(alpha, 0.0), 1.0)
        self._value: float | None = None

    def update(self, yaw_rad: float) -> float:
        if self._value is None:
            self._value = yaw_rad
        else:
            self._value = self.alpha * yaw_rad + (1.0 - self.alpha) * self._value
        return self._value


class RollingMedianFilter:
    def __init__(self, window_size: int) -> None:
        self._values: deque[float] = deque(maxlen=max(1, window_size))

    def update(self, value: float) -> float:
        self._values.append(value)
        return float(statistics.median(self._values))

    def reset(self) -> None:
        self._values.clear()


class MadOutlierRejector:
    def __init__(
        self,
        *,
        window_size: int,
        threshold: float,
        min_absolute_deviation: float,
    ) -> None:
        self._values: deque[float] = deque(maxlen=max(3, window_size))
        self._threshold = max(0.1, threshold)
        self._min_absolute_deviation = max(0.0, min_absolute_deviation)

    def accept(self, value: float) -> bool:
        if len(self._values) < 3:
            self._values.append(value)
            return True
        median = float(statistics.median(self._values))
        mad = float(statistics.median(abs(item - median) for item in self._values))
        allowed_deviation = max(self._min_absolute_deviation, self._threshold * mad)
        accepted = abs(value - median) <= allowed_deviation
        if accepted:
            self._values.append(value)
        return accepted

    def reset(self) -> None:
        self._values.clear()


class ExponentialMovingAverage:
    def __init__(self, alpha: float) -> None:
        self._alpha = min(max(alpha, 0.0), 1.0)
        self._value: float | None = None

    @property
    def value(self) -> float | None:
        return self._value

    def update(self, value: float) -> float:
        if self._value is None:
            self._value = value
        else:
            self._value = self._alpha * value + (1.0 - self._alpha) * self._value
        return self._value

    def reset(self) -> None:
        self._value = None


class OneDimensionalKalmanFilter:
    def __init__(self, *, process_variance: float, measurement_variance: float) -> None:
        self._process_variance = max(1e-9, process_variance)
        self._measurement_variance = max(1e-9, measurement_variance)
        self._estimate: float | None = None
        self._error_covariance = 1.0

    def update(self, measurement: float) -> float:
        if self._estimate is None:
            self._estimate = measurement
            return measurement
        self._error_covariance += self._process_variance
        gain = self._error_covariance / (self._error_covariance + self._measurement_variance)
        self._estimate = self._estimate + gain * (measurement - self._estimate)
        self._error_covariance = (1.0 - gain) * self._error_covariance
        return self._estimate

    def reset(self) -> None:
        self._estimate = None
        self._error_covariance = 1.0


@dataclass(frozen=True)
class FilteredScalar:
    value: float
    outlier_rejected: bool
    rate_limited: bool


class ScalarStabilityFilter:
    def __init__(
        self,
        *,
        settings: MeasurementSettings,
        max_rate_per_second: float,
        min_absolute_deviation: float,
        kalman_measurement_variance: float,
    ) -> None:
        self._median = RollingMedianFilter(settings.median_window_size)
        self._outliers = MadOutlierRejector(
            window_size=settings.mad_window_size,
            threshold=settings.mad_threshold,
            min_absolute_deviation=min_absolute_deviation,
        )
        self._ema = ExponentialMovingAverage(settings.ema_alpha)
        self._kalman = (
            OneDimensionalKalmanFilter(
                process_variance=settings.kalman_process_variance,
                measurement_variance=kalman_measurement_variance,
            )
            if settings.enable_kalman_filter
            else None
        )
        self._max_rate_per_second = max_rate_per_second
        self._last_timestamp: float | None = None
        self._last_value: float | None = None

    def update(self, raw_value: float, timestamp: float) -> FilteredScalar:
        outlier_rejected = not self._outliers.accept(raw_value)
        candidate = (
            self._last_value if outlier_rejected and self._last_value is not None else raw_value
        )
        assert candidate is not None
        median_value = self._median.update(candidate)
        smoothed = self._ema.update(median_value)
        if self._kalman is not None:
            smoothed = self._kalman.update(smoothed)

        rate_limited = False
        if self._last_timestamp is not None and self._last_value is not None:
            elapsed = max(0.0, timestamp - self._last_timestamp)
            if elapsed > 0.0:
                max_delta = self._max_rate_per_second * elapsed
                delta = smoothed - self._last_value
                if abs(delta) > max_delta:
                    smoothed = self._last_value + math.copysign(max_delta, delta)
                    rate_limited = True

        self._last_timestamp = timestamp
        self._last_value = smoothed
        return FilteredScalar(smoothed, outlier_rejected, rate_limited)

    def reset(self) -> None:
        self._median.reset()
        self._outliers.reset()
        self._ema.reset()
        if self._kalman is not None:
            self._kalman.reset()
        self._last_timestamp = None
        self._last_value = None


@dataclass(frozen=True)
class StabilityUpdate:
    filtered_distance_m: float | None
    filtered_angle_rad: float | None
    quality_score: float
    likely_lower_distance_m: float | None
    likely_upper_distance_m: float | None
    stability_state: StabilityState
    active_warnings: tuple[MeasurementWarning, ...]
    latest_detection_age_s: float | None
    valid: bool


class MeasurementStabilityPipeline:
    def __init__(
        self,
        *,
        settings: MeasurementSettings,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._clock = clock_fn
        self._distance_filter = ScalarStabilityFilter(
            settings=settings,
            max_rate_per_second=settings.max_distance_rate_m_s,
            min_absolute_deviation=settings.min_uncertainty_m * 2.0,
            kalman_measurement_variance=settings.kalman_measurement_variance,
        )
        self._angle_filter = ScalarStabilityFilter(
            settings=settings,
            max_rate_per_second=settings.max_angle_rate_rad_s,
            min_absolute_deviation=math.radians(2.0),
            kalman_measurement_variance=max(1e-6, settings.kalman_measurement_variance / 10.0),
        )
        self._stable_distances: deque[float] = deque(maxlen=settings.jitter_window_size)
        self._stable_angles: deque[float] = deque(maxlen=settings.jitter_window_size)
        self._state = StabilityState.no_face
        self._accepted_count = 0
        self._last_detection_timestamp: float | None = None
        self._last_processed_timestamp: float | None = None
        self._last_track_id: int | None = None
        self._last_filtered_distance_m: float | None = None
        self._last_filtered_angle_rad: float | None = None

    def update(
        self,
        *,
        raw_distance_m: float | None,
        raw_angle_rad: float | None,
        face: FaceDetection | None,
        calibration: ActiveCalibrationProfile | None,
        pose: HeadPoseResult | None,
        geometry_valid: bool,
        correction_skip_reason: YawCorrectionSkipReason,
    ) -> StabilityUpdate:
        if face is None:
            return self._mark_lost(MeasurementWarning.no_face)
        if calibration is None:
            return self._mark_lost(MeasurementWarning.missing_calibration)
        if (
            not geometry_valid
            or raw_distance_m is None
            or raw_angle_rad is None
            or not _finite(raw_distance_m, raw_angle_rad)
        ):
            return self._mark_lost(MeasurementWarning.invalid_geometry)

        if face.timestamp == self._last_processed_timestamp:
            return self._snapshot(
                face=face,
                calibration=calibration,
                pose=pose,
                warnings=(),
                correction_skip_reason=correction_skip_reason,
                valid=self._state in {StabilityState.tracking, StabilityState.unstable},
            )

        if self._state == StabilityState.lost:
            self._reset_filters()

        distance_result = self._distance_filter.update(raw_distance_m, face.timestamp)
        angle_result = self._angle_filter.update(raw_angle_rad, face.timestamp)
        self._last_processed_timestamp = face.timestamp
        self._last_detection_timestamp = face.timestamp
        self._last_filtered_distance_m = distance_result.value
        self._last_filtered_angle_rad = angle_result.value
        self._stable_distances.append(distance_result.value)
        self._stable_angles.append(angle_result.value)

        warnings = set[MeasurementWarning]()
        if distance_result.outlier_rejected or angle_result.outlier_rejected:
            warnings.add(MeasurementWarning.outlier_rejected)
        if distance_result.rate_limited or angle_result.rate_limited:
            warnings.add(MeasurementWarning.rate_limited)

        tracking_continuity = self._tracking_continuity(face)
        self._last_track_id = face.track_id
        quality = self._quality_score(
            face=face,
            calibration=calibration,
            pose=pose,
            tracking_continuity=tracking_continuity,
            warnings=warnings,
        )
        warnings.update(
            self._quality_warnings(
                face=face,
                calibration=calibration,
                pose=pose,
                correction_skip_reason=correction_skip_reason,
            )
        )

        if self._state in {StabilityState.no_face, StabilityState.lost}:
            self._accepted_count = 0
        self._accepted_count += 1
        if self._accepted_count < self._settings.acquiring_valid_samples:
            self._state = StabilityState.acquiring
            warnings.add(MeasurementWarning.acquiring)
        elif warnings.intersection(
            {
                MeasurementWarning.outlier_rejected,
                MeasurementWarning.rate_limited,
                MeasurementWarning.low_detector_confidence,
                MeasurementWarning.distance_jitter,
                MeasurementWarning.angle_jitter,
            }
        ):
            self._state = StabilityState.unstable
            warnings.add(MeasurementWarning.unstable)
        else:
            self._state = StabilityState.tracking

        lower, upper = self._uncertainty_interval()
        return StabilityUpdate(
            filtered_distance_m=distance_result.value,
            filtered_angle_rad=angle_result.value,
            quality_score=quality,
            likely_lower_distance_m=lower,
            likely_upper_distance_m=upper,
            stability_state=self._state,
            active_warnings=tuple(sorted(warnings, key=str)),
            latest_detection_age_s=0.0,
            valid=True,
        )

    def _mark_lost(self, warning: MeasurementWarning) -> StabilityUpdate:
        warnings = {warning}
        age = self._latest_detection_age()
        if self._last_detection_timestamp is None:
            self._state = StabilityState.no_face
            self._accepted_count = 0
            return StabilityUpdate(
                filtered_distance_m=None,
                filtered_angle_rad=None,
                quality_score=0.0,
                likely_lower_distance_m=None,
                likely_upper_distance_m=None,
                stability_state=self._state,
                active_warnings=tuple(sorted(warnings, key=str)),
                latest_detection_age_s=None,
                valid=False,
            )

        self._state = StabilityState.lost
        self._accepted_count = 0
        warnings.add(MeasurementWarning.lost_face)
        if age is None or age > self._settings.stale_clear_seconds:
            self._reset_filters()
            return StabilityUpdate(
                filtered_distance_m=None,
                filtered_angle_rad=None,
                quality_score=0.0,
                likely_lower_distance_m=None,
                likely_upper_distance_m=None,
                stability_state=self._state,
                active_warnings=tuple(sorted(warnings, key=str)),
                latest_detection_age_s=age,
                valid=False,
            )
        warnings.add(MeasurementWarning.stale_measurement)
        lower, upper = self._uncertainty_interval()
        return StabilityUpdate(
            filtered_distance_m=self._last_filtered_distance_m
            if age <= self._settings.stale_hold_seconds
            else None,
            filtered_angle_rad=self._last_filtered_angle_rad
            if age <= self._settings.stale_hold_seconds
            else None,
            quality_score=0.0,
            likely_lower_distance_m=lower if age <= self._settings.stale_hold_seconds else None,
            likely_upper_distance_m=upper if age <= self._settings.stale_hold_seconds else None,
            stability_state=self._state,
            active_warnings=tuple(sorted(warnings, key=str)),
            latest_detection_age_s=age,
            valid=False,
        )

    def _snapshot(
        self,
        *,
        face: FaceDetection,
        calibration: ActiveCalibrationProfile,
        pose: HeadPoseResult | None,
        warnings: tuple[MeasurementWarning, ...],
        correction_skip_reason: YawCorrectionSkipReason,
        valid: bool,
    ) -> StabilityUpdate:
        quality = self._quality_score(
            face=face,
            calibration=calibration,
            pose=pose,
            tracking_continuity=self._tracking_continuity(face),
            warnings=set(warnings),
        )
        merged_warnings = set(warnings)
        merged_warnings.update(
            self._quality_warnings(
                face=face,
                calibration=calibration,
                pose=pose,
                correction_skip_reason=correction_skip_reason,
            )
        )
        lower, upper = self._uncertainty_interval()
        return StabilityUpdate(
            filtered_distance_m=self._last_filtered_distance_m,
            filtered_angle_rad=self._last_filtered_angle_rad,
            quality_score=quality,
            likely_lower_distance_m=lower,
            likely_upper_distance_m=upper,
            stability_state=self._state,
            active_warnings=tuple(sorted(merged_warnings, key=str)),
            latest_detection_age_s=self._latest_detection_age(),
            valid=valid,
        )

    def _quality_score(
        self,
        *,
        face: FaceDetection,
        calibration: ActiveCalibrationProfile,
        pose: HeadPoseResult | None,
        tracking_continuity: float,
        warnings: set[MeasurementWarning],
    ) -> float:
        detector_score = face.confidence
        calibration_score = max(0.0, min(1.0, calibration.profile.quality_score / 100.0))
        width_score = max(0.0, min(1.0, face.width / self._settings.min_good_face_width_px))
        if face.width / face.frame_width >= self._settings.max_face_width_ratio:
            width_score = min(width_score, 0.5)
        boundary_score = 0.55 if self._face_near_boundary(face) else 1.0
        yaw_score = self._yaw_score(pose)
        distance_jitter_score = self._jitter_score(self._stable_distances, scale=0.20)
        angle_jitter_score = self._jitter_score(self._stable_angles, scale=math.radians(4.0))
        profile_score = 1.0 if str(calibration.profile.profile_type) == "personalised" else 0.75
        continuity_score = tracking_continuity

        if distance_jitter_score < 0.65:
            warnings.add(MeasurementWarning.distance_jitter)
        if angle_jitter_score < 0.65:
            warnings.add(MeasurementWarning.angle_jitter)

        score = (
            detector_score * 0.20
            + calibration_score * 0.18
            + width_score * 0.12
            + boundary_score * 0.10
            + yaw_score * 0.12
            + distance_jitter_score * 0.10
            + angle_jitter_score * 0.08
            + continuity_score * 0.05
            + profile_score * 0.05
        )
        if MeasurementWarning.outlier_rejected in warnings:
            score -= 0.15
        if MeasurementWarning.rate_limited in warnings:
            score -= 0.10
        return round(max(0.0, min(100.0, score * 100.0)), 2)

    def _quality_warnings(
        self,
        *,
        face: FaceDetection,
        calibration: ActiveCalibrationProfile,
        pose: HeadPoseResult | None,
        correction_skip_reason: YawCorrectionSkipReason,
    ) -> set[MeasurementWarning]:
        warnings = set[MeasurementWarning]()
        if face.confidence < self._settings.low_confidence_threshold:
            warnings.add(MeasurementWarning.low_detector_confidence)
        if str(calibration.profile.profile_type) == "generic":
            warnings.add(MeasurementWarning.generic_calibration)
        if calibration.scaled_from_native_resolution:
            warnings.add(MeasurementWarning.scaled_calibration)
        if self._face_near_boundary(face):
            warnings.add(MeasurementWarning.face_near_frame_boundary)
        if face.width < self._settings.min_good_face_width_px:
            warnings.add(MeasurementWarning.face_too_small)
        if face.width / face.frame_width >= self._settings.max_face_width_ratio:
            warnings.add(MeasurementWarning.face_too_close)
        if pose is not None and pose.yaw_rad is not None and abs(pose.yaw_rad) > math.radians(20):
            warnings.add(MeasurementWarning.high_yaw)
        if correction_skip_reason not in {
            YawCorrectionSkipReason.none,
            YawCorrectionSkipReason.pose_unavailable,
        }:
            warnings.add(MeasurementWarning.yaw_correction_skipped)
        return warnings

    def _tracking_continuity(self, face: FaceDetection) -> float:
        if face.track_id is None:
            return 0.75
        if self._last_track_id is None:
            return 0.85
        return 1.0 if face.track_id == self._last_track_id else 0.35

    def _uncertainty_interval(self) -> tuple[float | None, float | None]:
        if self._last_filtered_distance_m is None:
            return None, None
        spread = self._settings.min_uncertainty_m
        if len(self._stable_distances) >= 3:
            median = float(statistics.median(self._stable_distances))
            mad = float(statistics.median(abs(item - median) for item in self._stable_distances))
            spread = max(spread, mad * 1.4826)
        lower = max(0.0, self._last_filtered_distance_m - spread)
        upper = self._last_filtered_distance_m + spread
        return lower, upper

    def _latest_detection_age(self) -> float | None:
        if self._last_detection_timestamp is None:
            return None
        return max(0.0, self._clock() - self._last_detection_timestamp)

    def _reset_filters(self) -> None:
        self._distance_filter.reset()
        self._angle_filter.reset()
        self._stable_distances.clear()
        self._stable_angles.clear()
        self._last_filtered_distance_m = None
        self._last_filtered_angle_rad = None
        self._last_processed_timestamp = None
        self._last_track_id = None

    def _face_near_boundary(self, face: FaceDetection) -> bool:
        margin_x = face.frame_width * self._settings.boundary_margin_ratio
        margin_y = face.frame_height * self._settings.boundary_margin_ratio
        return (
            face.x <= margin_x
            or face.y <= margin_y
            or face.x + face.width >= face.frame_width - margin_x
            or face.y + face.height >= face.frame_height - margin_y
        )

    @staticmethod
    def _yaw_score(pose: HeadPoseResult | None) -> float:
        if pose is None or pose.yaw_rad is None or not pose.valid:
            return 0.70
        yaw = abs(pose.yaw_rad)
        if yaw <= math.radians(15):
            return 1.0
        if yaw >= math.radians(35):
            return 0.25
        return max(0.25, 1.0 - (yaw - math.radians(15)) / math.radians(20) * 0.75)

    @staticmethod
    def _jitter_score(values: deque[float], *, scale: float) -> float:
        if len(values) < 4:
            return 0.80
        median = float(statistics.median(values))
        mad = float(statistics.median(abs(item - median) for item in values))
        return max(0.0, min(1.0, 1.0 - mad / scale))


class FaceMeasurementService:
    def __init__(
        self,
        *,
        settings: MeasurementSettings | None = None,
        yaw_smoother: YawSmoother | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings or MeasurementSettings()
        self._yaw_smoother = yaw_smoother or YawSmoother()
        self._settings_lock = threading.RLock()
        self._stability = MeasurementStabilityPipeline(
            settings=self.settings,
            clock_fn=clock_fn,
        )

    def update_settings(self, settings: MeasurementSettings) -> None:
        with self._settings_lock:
            self.settings = settings
            self._stability = MeasurementStabilityPipeline(settings=settings)

    def estimate(
        self,
        *,
        face: FaceDetection | None,
        calibration: ActiveCalibrationProfile | None,
        pose: HeadPoseResult | None,
    ) -> FaceMeasurementResult:
        with self._settings_lock:
            current_settings = self.settings
        if face is None or calibration is None:
            reason = (
                YawCorrectionSkipReason.pose_unavailable
                if face is None
                else YawCorrectionSkipReason.missing_calibration
            )
            stability = self._stability.update(
                raw_distance_m=None,
                raw_angle_rad=None,
                face=face,
                calibration=calibration,
                pose=pose,
                geometry_valid=False,
                correction_skip_reason=reason,
            )
            return self._invalid(reason, stability)

        skip_reason = self._yaw_skip_reason(pose)
        correction_applied = skip_reason == YawCorrectionSkipReason.none
        yaw_rad = None
        if correction_applied and pose is not None and pose.yaw_rad is not None:
            yaw_rad = self._yaw_smoother.update(pose.yaw_rad)

        geometry = estimate_face_geometry(
            GeometryInput(
                face_x_px=face.x,
                face_y_px=face.y,
                face_width_px=face.width,
                face_height_px=face.height,
                frame_width_px=face.frame_width,
                frame_height_px=face.frame_height,
                focal_length_px=calibration.effective_focal_length_px,
                real_face_width_m=calibration.profile.real_face_width_m,
                principal_point_x_px=calibration.profile.principal_point.x,
                yaw_rad=yaw_rad,
                apply_yaw_correction=correction_applied,
                limits=current_settings.distance_limits,
            )
        )
        if not geometry.valid:
            stability = self._stability.update(
                raw_distance_m=None,
                raw_angle_rad=None,
                face=face,
                calibration=calibration,
                pose=pose,
                geometry_valid=False,
                correction_skip_reason=skip_reason,
            )
            return FaceMeasurementResult(
                raw_distance_m=None,
                filtered_distance_m=stability.filtered_distance_m,
                yaw_corrected_distance_m=None,
                angle_rad=None,
                filtered_angle_rad=stability.filtered_angle_rad,
                angle_deg=None,
                filtered_angle_deg=(
                    None
                    if stability.filtered_angle_rad is None
                    else math.degrees(stability.filtered_angle_rad)
                ),
                lateral_offset_m=None,
                correction_applied=False,
                correction_skip_reason=YawCorrectionSkipReason.invalid_geometry,
                guidance_state=self._guidance(skip_reason),
                quality_score=stability.quality_score,
                likely_lower_distance_m=stability.likely_lower_distance_m,
                likely_upper_distance_m=stability.likely_upper_distance_m,
                stability_state=stability.stability_state,
                active_warnings=stability.active_warnings,
                latest_detection_age_s=stability.latest_detection_age_s,
                valid=False,
                rejection_reason=str(geometry.rejection_reason),
                yaw_rad=yaw_rad,
                pose_confidence=None if pose is None else pose.confidence,
            )
        corrected = geometry.corrected_distance_m if correction_applied else geometry.raw_distance_m
        stability = self._stability.update(
            raw_distance_m=corrected,
            raw_angle_rad=geometry.angle_rad,
            face=face,
            calibration=calibration,
            pose=pose,
            geometry_valid=True,
            correction_skip_reason=skip_reason,
        )
        return FaceMeasurementResult(
            raw_distance_m=geometry.raw_distance_m,
            filtered_distance_m=stability.filtered_distance_m,
            yaw_corrected_distance_m=corrected,
            angle_rad=geometry.angle_rad,
            filtered_angle_rad=stability.filtered_angle_rad,
            angle_deg=geometry.angle_deg,
            filtered_angle_deg=(
                None
                if stability.filtered_angle_rad is None
                else math.degrees(stability.filtered_angle_rad)
            ),
            lateral_offset_m=geometry.lateral_offset_m,
            correction_applied=correction_applied,
            correction_skip_reason=skip_reason,
            guidance_state=self._guidance(skip_reason),
            quality_score=stability.quality_score,
            likely_lower_distance_m=stability.likely_lower_distance_m,
            likely_upper_distance_m=stability.likely_upper_distance_m,
            stability_state=stability.stability_state,
            active_warnings=stability.active_warnings,
            latest_detection_age_s=stability.latest_detection_age_s,
            valid=stability.valid,
            rejection_reason=None,
            yaw_rad=yaw_rad,
            pose_confidence=None if pose is None else pose.confidence,
        )

    def _yaw_skip_reason(self, pose: HeadPoseResult | None) -> YawCorrectionSkipReason:
        if not self.settings.yaw_correction_enabled:
            return YawCorrectionSkipReason.disabled
        if pose is None:
            return YawCorrectionSkipReason.pose_unavailable
        if not pose.valid or pose.yaw_rad is None:
            return YawCorrectionSkipReason.invalid_pose
        if pose.confidence < self.settings.min_pose_confidence:
            return YawCorrectionSkipReason.low_confidence
        if abs(pose.yaw_rad) > self.settings.max_safe_abs_yaw_rad:
            return YawCorrectionSkipReason.yaw_out_of_range
        return YawCorrectionSkipReason.none

    @staticmethod
    def _guidance(reason: YawCorrectionSkipReason) -> GuidanceState:
        if reason == YawCorrectionSkipReason.none:
            return GuidanceState.yaw_active
        if reason in {
            YawCorrectionSkipReason.pose_unavailable,
            YawCorrectionSkipReason.invalid_pose,
            YawCorrectionSkipReason.low_confidence,
        }:
            return GuidanceState.pose_unavailable
        return GuidanceState.face_forward

    def _invalid(
        self,
        reason: YawCorrectionSkipReason,
        stability: StabilityUpdate,
    ) -> FaceMeasurementResult:
        return FaceMeasurementResult(
            raw_distance_m=None,
            filtered_distance_m=stability.filtered_distance_m,
            yaw_corrected_distance_m=None,
            angle_rad=None,
            filtered_angle_rad=stability.filtered_angle_rad,
            angle_deg=None,
            filtered_angle_deg=(
                None
                if stability.filtered_angle_rad is None
                else math.degrees(stability.filtered_angle_rad)
            ),
            lateral_offset_m=None,
            correction_applied=False,
            correction_skip_reason=reason,
            guidance_state=self._guidance(reason),
            quality_score=stability.quality_score,
            likely_lower_distance_m=stability.likely_lower_distance_m,
            likely_upper_distance_m=stability.likely_upper_distance_m,
            stability_state=stability.stability_state,
            active_warnings=stability.active_warnings,
            latest_detection_age_s=stability.latest_detection_age_s,
            valid=False,
            rejection_reason=str(reason),
            yaw_rad=None,
            pose_confidence=None,
        )


def _finite(*values: float) -> bool:
    return all(math.isfinite(value) for value in values)
