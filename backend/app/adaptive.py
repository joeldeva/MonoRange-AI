from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.runtime import ProcessingMode, RuntimeSettings


class AdaptivePolicy(StrEnum):
    balanced = "balanced"
    search = "search"
    reacquire = "reacquire"
    load_shed = "load_shed"
    pose_focus = "pose_focus"
    stable_track = "stable_track"


@dataclass(frozen=True)
class SchedulerParameters:
    detector_frame_interval: int
    landmark_frame_interval: int
    annotation_fps: float
    metric_publish_hz: float
    jpeg_quality: int


@dataclass(frozen=True)
class AdaptiveInputs:
    camera_fps: float
    detector_fps: float
    processing_latency_ms: float
    cpu_utilisation_percent: float
    tracking_stability: float
    face_present: bool
    face_lost: bool
    recent_yaw_rad: float | None
    face_size_ratio: float
    recent_dropped_frames: int


@dataclass(frozen=True)
class SchedulerConfig:
    target_fps: float = 25.0
    fps_enter_margin: float = 3.0
    fps_exit_margin: float = 1.0
    latency_enter_ms: float = 80.0
    latency_exit_ms: float = 55.0
    cpu_enter_percent: float = 85.0
    cpu_exit_percent: float = 70.0
    dropped_frames_enter: int = 3
    stable_tracking_threshold: float = 0.82
    unstable_tracking_threshold: float = 0.55
    high_yaw_rad: float = math.radians(20.0)
    small_face_ratio: float = 0.12
    min_change_interval_s: float = 3.0
    detector_interval_bounds: tuple[int, int] = (1, 6)
    landmark_interval_bounds: tuple[int, int] = (1, 15)
    annotation_fps_bounds: tuple[float, float] = (5.0, 30.0)
    metric_hz_bounds: tuple[float, float] = (2.0, 15.0)
    jpeg_quality_bounds: tuple[int, int] = (50, 90)


@dataclass(frozen=True)
class SchedulerStatus:
    enabled: bool
    policy: AdaptivePolicy
    parameters: SchedulerParameters
    last_decision: str
    reason: str
    last_change_monotonic: float
    time_since_last_change_s: float


_ADAPTIVE_PROFILES = {
    AdaptivePolicy.balanced: SchedulerParameters(1, 5, 20.0, 10.0, 80),
    AdaptivePolicy.search: SchedulerParameters(1, 12, 15.0, 10.0, 70),
    AdaptivePolicy.reacquire: SchedulerParameters(1, 3, 15.0, 10.0, 70),
    AdaptivePolicy.load_shed: SchedulerParameters(3, 12, 10.0, 5.0, 60),
    AdaptivePolicy.pose_focus: SchedulerParameters(2, 2, 15.0, 10.0, 70),
    AdaptivePolicy.stable_track: SchedulerParameters(2, 10, 20.0, 8.0, 75),
}


class AdaptiveScheduler:
    """Deterministic adaptive policy with load hysteresis and transition cooldown."""

    def __init__(self, config: SchedulerConfig | None = None) -> None:
        self.config = config or SchedulerConfig()
        self._enabled = False
        self._policy = AdaptivePolicy.balanced
        self._parameters = self._bounded(_ADAPTIVE_PROFILES[self._policy])
        self._last_decision = "scheduler_disabled"
        self._reason = "fixed mode bypasses the adaptive scheduler"
        self._last_change_monotonic = 0.0
        self._overloaded = False

    def enable(self, *, now: float) -> SchedulerStatus:
        self._enabled = True
        self._overloaded = False
        self._policy = AdaptivePolicy.balanced
        self._parameters = self._bounded(_ADAPTIVE_PROFILES[self._policy])
        self._last_decision = "adaptive_enabled"
        self._reason = "adaptive mode selected; starting from balanced parameters"
        self._last_change_monotonic = now
        return self.status(now=now)

    def disable(
        self,
        *,
        parameters: SchedulerParameters,
        mode: ProcessingMode,
        now: float,
    ) -> SchedulerStatus:
        self._enabled = False
        self._overloaded = False
        self._policy = AdaptivePolicy.balanced
        self._parameters = self._bounded(parameters)
        self._last_decision = "fixed_mode_applied"
        self._reason = f"{mode} mode bypasses the adaptive scheduler"
        self._last_change_monotonic = now
        return self.status(now=now)

    def evaluate(self, inputs: AdaptiveInputs, *, now: float) -> SchedulerStatus:
        if not self._enabled:
            self._last_decision = "scheduler_bypassed"
            return self.status(now=now)

        candidate, reason = self._select_policy(inputs)
        if candidate == self._policy:
            self._last_decision = "hold_current_policy"
            self._reason = reason
            return self.status(now=now)

        elapsed = max(0.0, now - self._last_change_monotonic)
        if elapsed < self.config.min_change_interval_s:
            self._last_decision = "hold_for_hysteresis"
            remaining = self.config.min_change_interval_s - elapsed
            self._reason = f"{reason}; transition cooldown has {remaining:.2f}s remaining"
            return self.status(now=now)

        previous = self._policy
        self._policy = candidate
        self._parameters = self._bounded(_ADAPTIVE_PROFILES[candidate])
        self._last_change_monotonic = now
        self._last_decision = f"{previous}_to_{candidate}"
        self._reason = reason
        return self.status(now=now)

    def status(self, *, now: float) -> SchedulerStatus:
        return SchedulerStatus(
            enabled=self._enabled,
            policy=self._policy,
            parameters=self._parameters,
            last_decision=self._last_decision,
            reason=self._reason,
            last_change_monotonic=self._last_change_monotonic,
            time_since_last_change_s=max(0.0, now - self._last_change_monotonic),
        )

    def _select_policy(self, inputs: AdaptiveInputs) -> tuple[AdaptivePolicy, str]:
        overloaded, load_reason = self._update_overload_state(inputs)
        if not inputs.face_present or inputs.face_lost:
            return AdaptivePolicy.search, "face is absent or lost; detector frequency increased"
        if inputs.tracking_stability < self.config.unstable_tracking_threshold:
            return (
                AdaptivePolicy.reacquire,
                "face tracking is unstable; detection cadence increased",
            )
        if overloaded:
            return AdaptivePolicy.load_shed, load_reason
        if (
            inputs.recent_yaw_rad is not None
            and abs(self._finite(inputs.recent_yaw_rad)) >= self.config.high_yaw_rad
        ):
            return AdaptivePolicy.pose_focus, "recent yaw is elevated; landmark cadence increased"
        if inputs.face_size_ratio < self.config.small_face_ratio:
            return AdaptivePolicy.reacquire, "face is small in frame; detection cadence increased"
        if inputs.tracking_stability >= self.config.stable_tracking_threshold:
            return AdaptivePolicy.stable_track, "face track is stable; landmark cadence reduced"
        return AdaptivePolicy.balanced, "tracking and system load are within balanced thresholds"

    def _update_overload_state(self, inputs: AdaptiveInputs) -> tuple[bool, str]:
        camera_fps = self._finite(inputs.camera_fps)
        detector_fps = self._finite(inputs.detector_fps)
        latency_ms = self._finite(inputs.processing_latency_ms)
        cpu_percent = self._finite(inputs.cpu_utilisation_percent)
        expected_detector_fps = camera_fps / max(1, self._parameters.detector_frame_interval)
        detector_underperforming = (
            detector_fps > 0.0
            and expected_detector_fps > 0.0
            and detector_fps < max(4.0, expected_detector_fps * 0.65)
        )
        enter_reasons: list[str] = []
        if 0.0 < camera_fps < self.config.target_fps - self.config.fps_enter_margin:
            enter_reasons.append("camera FPS is below target")
        if detector_underperforming:
            enter_reasons.append("detector FPS is below its expected cadence")
        if latency_ms > self.config.latency_enter_ms:
            enter_reasons.append("processing latency is high")
        if cpu_percent > self.config.cpu_enter_percent:
            enter_reasons.append("CPU utilisation is high")
        if inputs.recent_dropped_frames >= self.config.dropped_frames_enter:
            enter_reasons.append("recent dropped-frame count is high")

        if not self._overloaded and enter_reasons:
            self._overloaded = True
        elif self._overloaded:
            recovered = (
                (
                    camera_fps <= 0.0
                    or camera_fps >= self.config.target_fps + self.config.fps_exit_margin
                )
                and not detector_underperforming
                and latency_ms < self.config.latency_exit_ms
                and cpu_percent < self.config.cpu_exit_percent
                and inputs.recent_dropped_frames == 0
            )
            if recovered:
                self._overloaded = False

        if self._overloaded:
            reason = (
                ", ".join(enter_reasons) if enter_reasons else "load remains above exit thresholds"
            )
            return True, f"{reason}; expensive operations reduced and latest frames prioritised"
        return False, "system load is below adaptive thresholds"

    def _bounded(self, parameters: SchedulerParameters) -> SchedulerParameters:
        config = self.config
        return SchedulerParameters(
            detector_frame_interval=max(
                config.detector_interval_bounds[0],
                min(config.detector_interval_bounds[1], int(parameters.detector_frame_interval)),
            ),
            landmark_frame_interval=max(
                config.landmark_interval_bounds[0],
                min(config.landmark_interval_bounds[1], int(parameters.landmark_frame_interval)),
            ),
            annotation_fps=max(
                config.annotation_fps_bounds[0],
                min(config.annotation_fps_bounds[1], self._finite(parameters.annotation_fps)),
            ),
            metric_publish_hz=max(
                config.metric_hz_bounds[0],
                min(config.metric_hz_bounds[1], self._finite(parameters.metric_publish_hz)),
            ),
            jpeg_quality=max(
                config.jpeg_quality_bounds[0],
                min(config.jpeg_quality_bounds[1], int(parameters.jpeg_quality)),
            ),
        )

    @staticmethod
    def _finite(value: float) -> float:
        return float(value) if math.isfinite(value) else 0.0


class OperatingModeController:
    def __init__(
        self,
        *,
        scheduler: AdaptiveScheduler | None = None,
        apply_parameters: Callable[[SchedulerParameters], None] | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._scheduler = scheduler or AdaptiveScheduler()
        self._apply_parameters = apply_parameters or (lambda _: None)
        self._clock = clock_fn
        self._lock = threading.RLock()
        self._mode = ProcessingMode.balanced
        self._status = self._scheduler.disable(
            parameters=self._fixed_parameters(self._mode, RuntimeSettings()),
            mode=self._mode,
            now=self._clock(),
        )

    def set_mode(self, mode: ProcessingMode, runtime: RuntimeSettings) -> SchedulerStatus:
        now = self._clock()
        with self._lock:
            self._mode = mode
            if mode == ProcessingMode.adaptive:
                self._status = self._scheduler.enable(now=now)
            else:
                self._status = self._scheduler.disable(
                    parameters=self._fixed_parameters(mode, runtime),
                    mode=mode,
                    now=now,
                )
            status = self._status
        self._apply_parameters(status.parameters)
        return status

    def refresh_fixed_mode(self, runtime: RuntimeSettings) -> SchedulerStatus:
        with self._lock:
            mode = self._mode
        if mode == ProcessingMode.adaptive:
            return self.status()
        return self.set_mode(mode, runtime)

    def evaluate(self, inputs: AdaptiveInputs) -> SchedulerStatus:
        now = self._clock()
        with self._lock:
            if self._mode != ProcessingMode.adaptive:
                self._status = self._scheduler.status(now=now)
                return self._status
            previous = self._status.parameters
            self._status = self._scheduler.evaluate(inputs, now=now)
            status = self._status
        if status.parameters != previous:
            self._apply_parameters(status.parameters)
        return status

    def status(self) -> SchedulerStatus:
        now = self._clock()
        with self._lock:
            self._status = self._scheduler.status(now=now)
            return self._status

    @staticmethod
    def _fixed_parameters(mode: ProcessingMode, runtime: RuntimeSettings) -> SchedulerParameters:
        intervals = {
            ProcessingMode.fast: (2, 10),
            ProcessingMode.balanced: (1, 5),
            ProcessingMode.accurate: (1, 2),
        }
        detector_interval, landmark_interval = intervals.get(mode, (1, 5))
        return SchedulerParameters(
            detector_frame_interval=detector_interval,
            landmark_frame_interval=landmark_interval,
            annotation_fps=runtime.mjpeg_max_fps,
            metric_publish_hz=runtime.metrics_update_hz,
            jpeg_quality=runtime.jpeg_quality,
        )
