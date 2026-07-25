from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "MonoRange AI Backend"
    app_version: str = "0.1.0"
    environment: str = "development"
    api_prefix: str = "/api"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )
    face_detector_model_path: Path = BACKEND_ROOT / "models" / "blaze_face_short_range.tflite"
    min_detection_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    face_selection_mode: str = "largest"
    calibration_profiles_path: Path = BACKEND_ROOT / "data" / "calibration_profiles.json"
    benchmark_sessions_path: Path = BACKEND_ROOT / "data" / "benchmarks"
    face_landmarker_model_path: Path = BACKEND_ROOT / "models" / "face_landmarker.task"
    pose_every_n_frames: int = Field(default=5, ge=1)
    min_pose_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    max_safe_abs_yaw_degrees: float = Field(default=35.0, gt=0.0, le=89.0)
    yaw_correction_enabled: bool = True
    measurement_median_window_size: int = Field(default=5, ge=1)
    measurement_mad_window_size: int = Field(default=9, ge=3)
    measurement_mad_threshold: float = Field(default=3.5, gt=0.0)
    measurement_ema_alpha: float = Field(default=0.30, ge=0.0, le=1.0)
    measurement_enable_kalman_filter: bool = False
    measurement_max_distance_rate_m_s: float = Field(default=2.5, gt=0.0)
    measurement_max_angle_rate_deg_s: float = Field(default=90.0, gt=0.0)
    measurement_stale_hold_seconds: float = Field(default=0.75, ge=0.0)
    measurement_stale_clear_seconds: float = Field(default=2.0, gt=0.0)
    measurement_min_uncertainty_m: float = Field(default=0.05, gt=0.0)
    adaptive_target_fps: float = Field(default=25.0, gt=0.0)
    adaptive_min_change_interval_seconds: float = Field(default=3.0, ge=0.0)
    adaptive_evaluation_interval_seconds: float = Field(default=0.5, gt=0.0)
    browser_camera_frame_timeout_seconds: float = Field(default=2.0, ge=0.5, le=10.0)
    browser_camera_max_frame_bytes: int = Field(default=4_000_000, ge=100_000, le=10_000_000)
    generic_horizontal_fov_degrees: float = Field(default=60.0, ge=30.0, le=120.0)
    generic_face_width_m: float = Field(default=0.145, ge=0.10, le=0.22)
    generic_calibration_quality: float = Field(default=25.0, ge=0.0, le=50.0)

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_prefix="MONORANGE_",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("face_detector_model_path")
    @classmethod
    def resolve_model_path(cls, value: Path) -> Path:
        return cls._resolve_backend_path(value)

    @field_validator("calibration_profiles_path")
    @classmethod
    def resolve_calibration_profiles_path(cls, value: Path) -> Path:
        return cls._resolve_backend_path(value)

    @field_validator("benchmark_sessions_path")
    @classmethod
    def resolve_benchmark_sessions_path(cls, value: Path) -> Path:
        return cls._resolve_backend_path(value)

    @field_validator("face_landmarker_model_path")
    @classmethod
    def resolve_face_landmarker_model_path(cls, value: Path) -> Path:
        return cls._resolve_backend_path(value)

    @classmethod
    def _resolve_backend_path(cls, value: Path) -> Path:
        if value.is_absolute():
            return value
        project_root = BACKEND_ROOT.parent
        project_relative = project_root / value
        if value.parts and value.parts[0] == "backend":
            return project_relative
        return BACKEND_ROOT / value


@lru_cache
def get_settings() -> Settings:
    return Settings()
