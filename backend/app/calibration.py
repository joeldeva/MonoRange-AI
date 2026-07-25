from __future__ import annotations

import json
import math
import os
import statistics
import threading
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from app.detection import DetectionResult, FaceDetection
from app.geometry import focal_length_from_calibration, scale_focal_length


class CalibrationProfileType(StrEnum):
    generic = "generic"
    personalised = "personalised"


class CalibrationSessionState(StrEnum):
    idle = "idle"
    collecting = "collecting"
    cancelled = "cancelled"
    completed = "completed"


class CalibrationSampleRejectionReason(StrEnum):
    no_detection_result = "no_detection_result"
    selected_face_missing = "selected_face_missing"
    not_exactly_one_face = "not_exactly_one_face"
    low_confidence = "low_confidence"
    face_not_fully_in_frame = "face_not_fully_in_frame"
    face_width_too_small = "face_width_too_small"
    excessive_head_rotation = "excessive_head_rotation"
    duplicate_frame = "duplicate_frame"
    unstable_face = "unstable_face"
    sample_capacity_reached = "sample_capacity_reached"


@dataclass(frozen=True)
class CameraResolution:
    width: int
    height: int


@dataclass(frozen=True)
class PrincipalPoint:
    x: float
    y: float


@dataclass(frozen=True)
class CalibrationProfile:
    profile_id: str
    profile_name: str
    profile_type: CalibrationProfileType
    camera_index: int
    camera_resolution: CameraResolution
    real_face_width_m: float
    reference_distance_m: float
    focal_length_px: float
    principal_point: PrincipalPoint
    accepted_samples: int
    rejected_samples: int
    median_face_width_px: float
    face_width_stddev_px: float
    quality_score: float
    created_timestamp: str
    updated_timestamp: str


@dataclass(frozen=True)
class ActiveCalibrationProfile:
    profile: CalibrationProfile
    effective_focal_length_px: float
    scaled_from_native_resolution: bool


@dataclass(frozen=True)
class CalibrationSessionConfig:
    profile_name: str
    profile_type: CalibrationProfileType
    camera_index: int
    camera_resolution: CameraResolution
    real_face_width_m: float
    reference_distance_m: float
    principal_point: PrincipalPoint
    required_valid_samples: int = 60
    min_confidence: float = 0.7
    min_face_width_px: float = 20.0
    max_abs_yaw_rad: float | None = None
    max_center_shift_ratio: float = 0.05
    max_width_change_ratio: float = 0.10


@dataclass(frozen=True)
class CalibrationSessionStatus:
    state: CalibrationSessionState
    config: CalibrationSessionConfig | None
    accepted_samples: int
    rejected_samples: int
    latest_rejection_reason: CalibrationSampleRejectionReason | None
    can_complete: bool


@dataclass(frozen=True)
class CalibrationCompleteResult:
    completed: bool
    profile: CalibrationProfile | None
    reason: str | None


@dataclass(frozen=True)
class CalibrationSample:
    face_width_px: float
    confidence: float


@dataclass(frozen=True)
class CalibrationStorageStatus:
    state: str
    warning: str | None
    quarantined_path: str | None


class CalibrationProfileStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._status = CalibrationStorageStatus("empty", None, None)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load_profiles(self) -> list[CalibrationProfile]:
        with self._lock:
            if not self.path.exists():
                return []
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                profiles = [self._profile_from_json(item) for item in payload.get("profiles", [])]
                self._status = CalibrationStorageStatus("healthy", None, None)
                return profiles
            except Exception:
                corrupt_path = self.path.with_suffix(self.path.suffix + ".corrupt")
                try:
                    os.replace(self.path, corrupt_path)
                    self._status = CalibrationStorageStatus(
                        "corrupt_quarantined",
                        "calibration_json_corrupt",
                        str(corrupt_path),
                    )
                except OSError:
                    self._status = CalibrationStorageStatus(
                        "corrupt_unquarantined",
                        "calibration_json_corrupt_quarantine_failed",
                        None,
                    )
                return []

    def save_profiles(self, profiles: list[CalibrationProfile]) -> None:
        with self._lock:
            original = self.path.read_bytes() if self.path.exists() else None
            tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
            payload = {
                "profiles": [self._profile_to_json(profile) for profile in profiles],
            }
            try:
                tmp_path.write_text(
                    json.dumps(payload, indent=2, allow_nan=False),
                    encoding="utf-8",
                )
                os.replace(tmp_path, self.path)
                self._status = CalibrationStorageStatus("healthy", None, None)
            except Exception:
                self._status = CalibrationStorageStatus(
                    "save_failed",
                    "calibration_profile_save_failed",
                    self._status.quarantined_path,
                )
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                if original is not None and not self.path.exists():
                    self.path.write_bytes(original)
                raise

    def status(self) -> CalibrationStorageStatus:
        with self._lock:
            return self._status

    def upsert_profile(self, profile: CalibrationProfile) -> None:
        profiles = [item for item in self.load_profiles() if item.profile_id != profile.profile_id]
        profiles.append(profile)
        self.save_profiles(profiles)

    def delete_profile(self, profile_id: str) -> bool:
        profiles = self.load_profiles()
        next_profiles = [profile for profile in profiles if profile.profile_id != profile_id]
        if len(next_profiles) == len(profiles):
            return False
        self.save_profiles(next_profiles)
        return True

    def get_profile(self, profile_id: str) -> CalibrationProfile | None:
        for profile in self.load_profiles():
            if profile.profile_id == profile_id:
                return profile
        return None

    @staticmethod
    def _profile_to_json(profile: CalibrationProfile) -> dict:
        payload = asdict(profile)
        payload["profile_type"] = str(profile.profile_type)
        return payload

    @staticmethod
    def _profile_from_json(payload: dict) -> CalibrationProfile:
        profile = CalibrationProfile(
            profile_id=str(payload["profile_id"]),
            profile_name=str(payload["profile_name"]),
            profile_type=CalibrationProfileType(payload["profile_type"]),
            camera_index=int(payload["camera_index"]),
            camera_resolution=CameraResolution(**payload["camera_resolution"]),
            real_face_width_m=float(payload["real_face_width_m"]),
            reference_distance_m=float(payload["reference_distance_m"]),
            focal_length_px=float(payload["focal_length_px"]),
            principal_point=PrincipalPoint(**payload["principal_point"]),
            accepted_samples=int(payload["accepted_samples"]),
            rejected_samples=int(payload["rejected_samples"]),
            median_face_width_px=float(payload["median_face_width_px"]),
            face_width_stddev_px=float(payload["face_width_stddev_px"]),
            quality_score=float(payload["quality_score"]),
            created_timestamp=str(payload["created_timestamp"]),
            updated_timestamp=str(payload["updated_timestamp"]),
        )
        CalibrationProfileStore._validate_profile(profile)
        return profile

    @staticmethod
    def _validate_profile(profile: CalibrationProfile) -> None:
        finite_values = (
            float(profile.camera_resolution.width),
            float(profile.camera_resolution.height),
            profile.real_face_width_m,
            profile.reference_distance_m,
            profile.focal_length_px,
            profile.principal_point.x,
            profile.principal_point.y,
            float(profile.accepted_samples),
            float(profile.rejected_samples),
            profile.median_face_width_px,
            profile.face_width_stddev_px,
            profile.quality_score,
        )
        if not all(math.isfinite(value) for value in finite_values):
            raise ValueError("profile contains non-finite values")
        if profile.camera_resolution.width <= 0 or profile.camera_resolution.height <= 0:
            raise ValueError("profile contains invalid resolution")
        if profile.real_face_width_m <= 0 or profile.reference_distance_m <= 0:
            raise ValueError("profile contains invalid calibration dimensions")
        if profile.focal_length_px <= 0 or profile.median_face_width_px <= 0:
            raise ValueError("profile contains invalid focal data")


class CalibrationManager:
    def __init__(self, store: CalibrationProfileStore) -> None:
        self._store = store
        self._lock = threading.RLock()
        self._state = CalibrationSessionState.idle
        self._config: CalibrationSessionConfig | None = None
        self._samples: list[CalibrationSample] = []
        self._rejected_samples = 0
        self._latest_rejection_reason: CalibrationSampleRejectionReason | None = None
        self._last_frame_timestamp: float | None = None
        self._last_accepted_face: FaceDetection | None = None
        self._active_profile_id: str | None = None

    def start_session(self, config: CalibrationSessionConfig) -> CalibrationSessionStatus:
        self._validate_config(config)
        with self._lock:
            self._state = CalibrationSessionState.collecting
            self._config = config
            self._samples = []
            self._rejected_samples = 0
            self._latest_rejection_reason = None
            self._last_frame_timestamp = None
            self._last_accepted_face = None
            return self.status()

    def ingest_detection_result(self, result: DetectionResult | None) -> bool:
        with self._lock:
            if self._state != CalibrationSessionState.collecting or self._config is None:
                return False
            accepted, reason = self._validate_detection_result(result, self._config)
            if not accepted:
                self._rejected_samples += 1
                self._latest_rejection_reason = reason
                return False
            assert result is not None and result.selected_face is not None
            sample_capacity = max(
                self._config.required_valid_samples * 2,
                self._config.required_valid_samples + 60,
            )
            if len(self._samples) >= sample_capacity:
                self._rejected_samples += 1
                self._latest_rejection_reason = (
                    CalibrationSampleRejectionReason.sample_capacity_reached
                )
                return False
            self._samples.append(
                CalibrationSample(
                    face_width_px=result.selected_face.width,
                    confidence=result.selected_face.confidence,
                )
            )
            self._last_frame_timestamp = result.timestamp
            self._last_accepted_face = result.selected_face
            self._latest_rejection_reason = None
            return True

    def complete_session(self) -> CalibrationCompleteResult:
        with self._lock:
            if self._state != CalibrationSessionState.collecting or self._config is None:
                return CalibrationCompleteResult(False, None, "no_active_calibration_session")
            filtered_samples = self._mad_filtered_samples(self._samples)
            if len(filtered_samples) < self._config.required_valid_samples:
                return CalibrationCompleteResult(False, None, "insufficient_valid_samples")
            profile = self._build_profile(self._config, filtered_samples)
            try:
                self._store.upsert_profile(profile)
            except Exception:
                return CalibrationCompleteResult(False, None, "profile_save_failed")
            self._active_profile_id = profile.profile_id
            self._state = CalibrationSessionState.completed
            return CalibrationCompleteResult(True, profile, None)

    def cancel_session(self) -> CalibrationSessionStatus:
        with self._lock:
            self._state = CalibrationSessionState.cancelled
            self._config = None
            self._samples = []
            self._rejected_samples = 0
            self._latest_rejection_reason = None
            self._last_frame_timestamp = None
            self._last_accepted_face = None
            return self.status()

    def status(self) -> CalibrationSessionStatus:
        return CalibrationSessionStatus(
            state=self._state,
            config=self._config,
            accepted_samples=len(self._samples),
            rejected_samples=self._rejected_samples,
            latest_rejection_reason=self._latest_rejection_reason,
            can_complete=bool(
                self._config is not None
                and len(self._mad_filtered_samples(self._samples))
                >= self._config.required_valid_samples
            ),
        )

    def list_profiles(self) -> list[CalibrationProfile]:
        return self._store.load_profiles()

    def storage_status(self) -> CalibrationStorageStatus:
        return self._store.status()

    def activate_profile(self, profile_id: str) -> bool:
        if self._store.get_profile(profile_id) is None:
            return False
        self._active_profile_id = profile_id
        return True

    def activate_generic_profile(self) -> None:
        self._active_profile_id = None

    def delete_profile(self, profile_id: str) -> bool:
        deleted = self._store.delete_profile(profile_id)
        if deleted and self._active_profile_id == profile_id:
            self._active_profile_id = None
        return deleted

    def active_profile(
        self,
        current_resolution: CameraResolution,
    ) -> ActiveCalibrationProfile | None:
        if self._active_profile_id is None:
            return None
        profile = self._store.get_profile(self._active_profile_id)
        if profile is None:
            return None
        native_width = profile.camera_resolution.width
        scaled = native_width != current_resolution.width
        effective_fx = (
            scale_focal_length(
                calibration_fx_px=profile.focal_length_px,
                calibration_width_px=native_width,
                current_width_px=current_resolution.width,
            )
            if scaled
            else profile.focal_length_px
        )
        return ActiveCalibrationProfile(
            profile=profile,
            effective_focal_length_px=effective_fx,
            scaled_from_native_resolution=scaled,
        )

    def _validate_detection_result(
        self,
        result: DetectionResult | None,
        config: CalibrationSessionConfig,
    ) -> tuple[bool, CalibrationSampleRejectionReason | None]:
        if result is None:
            return False, CalibrationSampleRejectionReason.no_detection_result
        if (
            self._last_frame_timestamp is not None
            and result.timestamp == self._last_frame_timestamp
        ):
            return False, CalibrationSampleRejectionReason.duplicate_frame
        if len(result.faces) != 1:
            return False, CalibrationSampleRejectionReason.not_exactly_one_face
        if result.selected_face is None:
            return False, CalibrationSampleRejectionReason.selected_face_missing
        face = result.selected_face
        if face.confidence < config.min_confidence:
            return False, CalibrationSampleRejectionReason.low_confidence
        if not self._face_fully_in_frame(face):
            return False, CalibrationSampleRejectionReason.face_not_fully_in_frame
        if face.width < config.min_face_width_px:
            return False, CalibrationSampleRejectionReason.face_width_too_small
        if (
            config.max_abs_yaw_rad is not None
            and face.yaw_rad is not None
            and abs(face.yaw_rad) > config.max_abs_yaw_rad
        ):
            return False, CalibrationSampleRejectionReason.excessive_head_rotation
        if self._last_accepted_face is not None and not self._face_is_stable(
            self._last_accepted_face,
            face,
            config,
        ):
            return False, CalibrationSampleRejectionReason.unstable_face
        return True, None

    @staticmethod
    def _face_fully_in_frame(face: FaceDetection) -> bool:
        return (
            face.x >= 0
            and face.y >= 0
            and face.x + face.width <= face.frame_width
            and face.y + face.height <= face.frame_height
        )

    @staticmethod
    def _face_is_stable(
        previous: FaceDetection,
        current: FaceDetection,
        config: CalibrationSessionConfig,
    ) -> bool:
        diagonal = math.hypot(current.frame_width, current.frame_height)
        center_shift = math.hypot(
            current.center_x - previous.center_x,
            current.center_y - previous.center_y,
        )
        width_change_ratio = abs(current.width - previous.width) / previous.width
        return (
            center_shift <= diagonal * config.max_center_shift_ratio
            and width_change_ratio <= config.max_width_change_ratio
        )

    @staticmethod
    def _mad_filtered_samples(samples: list[CalibrationSample]) -> list[CalibrationSample]:
        if len(samples) < 3:
            return samples
        widths = [sample.face_width_px for sample in samples]
        median = statistics.median(widths)
        deviations = [abs(width - median) for width in widths]
        mad = statistics.median(deviations)
        if mad == 0:
            return [sample for sample in samples if sample.face_width_px == median]
        threshold = 3.5 * mad
        return [sample for sample in samples if abs(sample.face_width_px - median) <= threshold]

    def _build_profile(
        self,
        config: CalibrationSessionConfig,
        samples: list[CalibrationSample],
    ) -> CalibrationProfile:
        widths = [sample.face_width_px for sample in samples]
        confidences = [sample.confidence for sample in samples]
        median_width = statistics.median(widths)
        stddev = statistics.pstdev(widths) if len(widths) > 1 else 0.0
        focal_length_px = focal_length_from_calibration(
            measured_face_width_px=median_width,
            known_distance_m=config.reference_distance_m,
            real_face_width_m=config.real_face_width_m,
        )
        now = datetime.now(UTC).isoformat()
        return CalibrationProfile(
            profile_id=str(uuid.uuid4()),
            profile_name=config.profile_name,
            profile_type=config.profile_type,
            camera_index=config.camera_index,
            camera_resolution=config.camera_resolution,
            real_face_width_m=config.real_face_width_m,
            reference_distance_m=config.reference_distance_m,
            focal_length_px=focal_length_px,
            principal_point=config.principal_point,
            accepted_samples=len(samples),
            rejected_samples=self._rejected_samples + (len(self._samples) - len(samples)),
            median_face_width_px=median_width,
            face_width_stddev_px=stddev,
            quality_score=self._quality_score(samples, confidences, median_width, stddev),
            created_timestamp=now,
            updated_timestamp=now,
        )

    def _quality_score(
        self,
        samples: list[CalibrationSample],
        confidences: list[float],
        median_width: float,
        stddev: float,
    ) -> float:
        assert self._config is not None
        sample_score = min(1.0, len(samples) / self._config.required_valid_samples)
        variation_ratio = stddev / median_width if median_width > 0 else 1.0
        variation_score = max(0.0, 1.0 - variation_ratio * 8.0)
        confidence_score = statistics.fmean(confidences) if confidences else 0.0
        total = len(samples) + self._rejected_samples
        rejection_ratio = self._rejected_samples / total if total else 0.0
        rejection_score = max(0.0, 1.0 - rejection_ratio)
        score = (
            sample_score * 0.30
            + variation_score * 0.30
            + confidence_score * 0.25
            + rejection_score * 0.15
        )
        return max(0.0, min(100.0, score * 100.0))

    @staticmethod
    def _validate_config(config: CalibrationSessionConfig) -> None:
        if not config.profile_name.strip():
            raise ValueError("profile_name_required")
        if config.camera_resolution.width <= 0 or config.camera_resolution.height <= 0:
            raise ValueError("invalid_camera_resolution")
        if config.real_face_width_m <= 0:
            raise ValueError("invalid_real_face_width")
        if config.reference_distance_m <= 0:
            raise ValueError("invalid_reference_distance")
        if config.required_valid_samples <= 0:
            raise ValueError("invalid_required_valid_samples")
        if not 0 <= config.min_confidence <= 1:
            raise ValueError("invalid_min_confidence")
        if config.min_face_width_px <= 0:
            raise ValueError("invalid_min_face_width")
        if config.max_center_shift_ratio <= 0:
            raise ValueError("invalid_max_center_shift_ratio")
        if config.max_width_change_ratio <= 0:
            raise ValueError("invalid_max_width_change_ratio")
