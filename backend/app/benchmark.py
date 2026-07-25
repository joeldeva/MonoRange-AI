from __future__ import annotations

import csv
import json
import logging
import math
import os
import statistics
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from io import StringIO
from pathlib import Path

logger = logging.getLogger(__name__)


class BenchmarkState(StrEnum):
    idle = "idle"
    running = "running"
    completed = "completed"
    stopped = "stopped"


@dataclass(frozen=True)
class BenchmarkTestCase:
    ground_truth_distance_m: float
    ground_truth_lateral_offset_m: float
    ground_truth_angle_deg: float
    lighting_label: str
    pose_label: str
    selected_mode: str
    calibration_profile_id: str | None
    duration_seconds: float
    notes: str = ""
    simulation_mode: bool = False
    save_snapshots: bool = False


@dataclass(frozen=True)
class BenchmarkSample:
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
    warnings: tuple[str, ...] = ()
    missing_detection: bool = False
    snapshot_path: str | None = None


@dataclass(frozen=True)
class BenchmarkSummary:
    session_id: str
    state: BenchmarkState
    test_case: BenchmarkTestCase | None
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


@dataclass(frozen=True)
class BenchmarkSession:
    session_id: str
    state: BenchmarkState
    test_case: BenchmarkTestCase | None
    samples: tuple[BenchmarkSample, ...]
    summary: BenchmarkSummary
    warnings: tuple[str, ...] = ()


SampleProvider = Callable[[], BenchmarkSample]


def ground_truth_angle_deg(distance_m: float, lateral_offset_m: float) -> float:
    if not math.isfinite(distance_m) or not math.isfinite(lateral_offset_m):
        raise ValueError("non_finite_ground_truth")
    if distance_m <= 0:
        raise ValueError("invalid_ground_truth_distance")
    return math.degrees(math.atan2(lateral_offset_m, distance_m))


def calculate_summary(
    *,
    session_id: str,
    state: BenchmarkState,
    test_case: BenchmarkTestCase | None,
    samples: list[BenchmarkSample],
    started_at: str | None,
    ended_at: str | None,
) -> BenchmarkSummary:
    valid_samples = [sample for sample in samples if sample.valid]
    missing_count = sum(1 for sample in samples if sample.missing_detection)
    distance_errors = (
        [
            abs(sample.filtered_distance_m - test_case.ground_truth_distance_m)
            for sample in valid_samples
            if sample.filtered_distance_m is not None
        ]
        if test_case is not None
        else []
    )
    angle_errors = (
        [
            abs(sample.filtered_angle_deg - test_case.ground_truth_angle_deg)
            for sample in valid_samples
            if sample.filtered_angle_deg is not None
        ]
        if test_case is not None
        else []
    )
    filtered_distances = [
        sample.filtered_distance_m
        for sample in valid_samples
        if sample.filtered_distance_m is not None
    ]
    filtered_angles = [
        sample.filtered_angle_deg
        for sample in valid_samples
        if sample.filtered_angle_deg is not None
    ]
    fps_values = [
        sample.detector_fps
        for sample in samples
        if math.isfinite(sample.detector_fps) and sample.detector_fps > 0
    ]
    latencies = [
        sample.latency_ms
        for sample in samples
        if sample.latency_ms is not None and math.isfinite(sample.latency_ms)
    ]
    return BenchmarkSummary(
        session_id=session_id,
        state=state,
        test_case=test_case,
        sample_count=len(samples),
        valid_sample_count=len(valid_samples),
        invalid_sample_count=len(samples) - len(valid_samples),
        missing_detection_count=missing_count,
        mean_absolute_distance_error_m=_mean(distance_errors),
        median_absolute_distance_error_m=_median(distance_errors),
        root_mean_squared_distance_error_m=_rmse(distance_errors),
        p95_absolute_distance_error_m=_percentile(distance_errors, 95),
        mean_absolute_angle_error_deg=_mean(angle_errors),
        median_absolute_angle_error_deg=_median(angle_errors),
        percent_within_0_50_m=_percent_within(distance_errors, 0.50),
        percent_within_1_00_m=_percent_within(distance_errors, 1.00),
        detection_success_rate=(len(valid_samples) / len(samples) if samples else None),
        stationary_distance_jitter_m=_pstdev(filtered_distances),
        stationary_angle_jitter_deg=_pstdev(filtered_angles),
        average_fps=_mean(fps_values),
        p05_fps=_percentile(fps_values, 5),
        average_latency_ms=_mean(latencies),
        p95_latency_ms=_percentile(latencies, 95),
        started_at=started_at,
        ended_at=ended_at,
    )


class BenchmarkService:
    def __init__(
        self,
        *,
        storage_dir: Path,
        sample_provider: SampleProvider,
        sample_hz: float = 10.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
        max_samples: int = 36_000,
    ) -> None:
        self._storage_dir = storage_dir
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._sample_provider = sample_provider
        self._sample_hz = max(1.0, min(30.0, sample_hz))
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._max_samples = max(1, max_samples)
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._session_id: str | None = None
        self._state = BenchmarkState.idle
        self._test_case: BenchmarkTestCase | None = None
        self._samples: deque[BenchmarkSample] = deque(maxlen=self._max_samples)
        self._discarded_sample_count = 0
        self._persistence_error: str | None = None
        self._started_at: str | None = None
        self._ended_at: str | None = None
        self._started_clock: float | None = None

    def start(self, test_case: BenchmarkTestCase) -> BenchmarkSession:
        self._validate_test_case(test_case)
        with self._lock:
            if self._state == BenchmarkState.running:
                raise RuntimeError("benchmark_already_running")
            self._session_id = str(uuid.uuid4())
            self._state = BenchmarkState.running
            self._test_case = test_case
            self._samples = deque(maxlen=self._max_samples)
            self._discarded_sample_count = 0
            self._persistence_error = None
            self._started_at = datetime.now(UTC).isoformat()
            self._ended_at = None
            self._started_clock = self._clock()
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run, name="monorange-benchmark", daemon=True
            )
            self._thread.start()
            return self.session()

    def stop(self) -> BenchmarkSession:
        with self._lock:
            if self._state != BenchmarkState.running:
                return self.session()
            self._stop_event.set()
            thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2.0)
        with self._lock:
            if self._state == BenchmarkState.running:
                self._state = BenchmarkState.stopped
                self._ended_at = datetime.now(UTC).isoformat()
            self._thread = None
            session = self.session()
            self._try_persist_session(session)
            return self.session()

    def reset(self) -> BenchmarkSession:
        self.stop()
        with self._lock:
            self._state = BenchmarkState.idle
            self._session_id = None
            self._test_case = None
            self._samples = deque(maxlen=self._max_samples)
            self._discarded_sample_count = 0
            self._persistence_error = None
            self._started_at = None
            self._ended_at = None
            self._started_clock = None
            return self.session()

    def session(self) -> BenchmarkSession:
        with self._lock:
            session_id = self._session_id or "none"
            test_case = self._test_case
            summary = calculate_summary(
                session_id=session_id,
                state=self._state,
                test_case=test_case,
                samples=list(self._samples),
                started_at=self._started_at,
                ended_at=self._ended_at,
            )
            return BenchmarkSession(
                session_id=session_id,
                state=self._state,
                test_case=test_case,
                samples=tuple(self._samples),
                summary=summary,
                warnings=tuple(
                    warning
                    for warning in (
                        (
                            f"benchmark_sample_limit_reached:{self._discarded_sample_count}"
                            if self._discarded_sample_count
                            else None
                        ),
                        self._persistence_error,
                    )
                    if warning is not None
                ),
            )

    def export_json(self) -> str:
        return json.dumps(_session_to_json(self.session()), indent=2, allow_nan=False)

    def export_csv(self) -> str:
        output = StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=[
                "timestamp",
                "elapsed_seconds",
                "valid",
                "raw_distance_m",
                "filtered_distance_m",
                "raw_angle_deg",
                "filtered_angle_deg",
                "lateral_offset_m",
                "camera_fps",
                "detector_fps",
                "latency_ms",
                "confidence",
                "yaw_rad",
                "warnings",
                "missing_detection",
            ],
        )
        writer.writeheader()
        for sample in self.session().samples:
            row = asdict(sample)
            row["warnings"] = "|".join(sample.warnings)
            writer.writerow(row)
        return output.getvalue()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                test_case = self._test_case
                started_clock = self._started_clock
            if test_case is None or started_clock is None:
                return
            elapsed = self._clock() - started_clock
            if elapsed >= test_case.duration_seconds:
                with self._lock:
                    self._state = BenchmarkState.completed
                    self._ended_at = datetime.now(UTC).isoformat()
                    session = self.session()
                self._try_persist_session(session)
                return
            try:
                sample = self._sample_provider()
            except Exception:
                sample = BenchmarkSample(
                    timestamp=time.time(),
                    elapsed_seconds=elapsed,
                    valid=False,
                    raw_distance_m=None,
                    filtered_distance_m=None,
                    raw_angle_deg=None,
                    filtered_angle_deg=None,
                    lateral_offset_m=None,
                    camera_fps=0.0,
                    detector_fps=0.0,
                    latency_ms=None,
                    confidence=None,
                    yaw_rad=None,
                    warnings=("sample_provider_failed",),
                    missing_detection=True,
                )
            with self._lock:
                if len(self._samples) == self._max_samples:
                    self._discarded_sample_count += 1
                self._samples.append(
                    BenchmarkSample(
                        **{
                            **asdict(sample),
                            "elapsed_seconds": elapsed,
                            "snapshot_path": None,
                        }
                    )
                )
            self._sleep(1.0 / self._sample_hz)

    def _persist_session(self, session: BenchmarkSession) -> None:
        if session.session_id == "none":
            return
        path = self._storage_dir / f"{session.session_id}.json"
        tmp_path = path.with_suffix(".json.tmp")
        try:
            tmp_path.write_text(
                json.dumps(_session_to_json(session), indent=2, allow_nan=False),
                encoding="utf-8",
            )
            os.replace(tmp_path, path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def _try_persist_session(self, session: BenchmarkSession) -> None:
        try:
            self._persist_session(session)
        except Exception:
            logger.exception("benchmark_persistence_failed session_id=%s", session.session_id)
            with self._lock:
                self._persistence_error = "benchmark_persistence_failed"

    @staticmethod
    def _validate_test_case(test_case: BenchmarkTestCase) -> None:
        if test_case.ground_truth_distance_m <= 0:
            raise ValueError("invalid_ground_truth_distance")
        if test_case.duration_seconds <= 0:
            raise ValueError("invalid_duration")
        if test_case.duration_seconds > 3600:
            raise ValueError("duration_exceeds_one_hour_limit")
        finite_values = (
            test_case.ground_truth_distance_m,
            test_case.ground_truth_lateral_offset_m,
            test_case.ground_truth_angle_deg,
            test_case.duration_seconds,
        )
        if not all(math.isfinite(value) for value in finite_values):
            raise ValueError("non_finite_test_case")


def _session_to_json(session: BenchmarkSession) -> dict:
    return {
        "session_id": session.session_id,
        "state": str(session.state),
        "test_case": None if session.test_case is None else asdict(session.test_case),
        "summary": asdict(session.summary),
        "warnings": list(session.warnings),
        "samples": [asdict(sample) for sample in session.samples],
    }


def _mean(values: list[float]) -> float | None:
    return None if not values else statistics.fmean(values)


def _median(values: list[float]) -> float | None:
    return None if not values else float(statistics.median(values))


def _rmse(values: list[float]) -> float | None:
    return None if not values else math.sqrt(statistics.fmean(value * value for value in values))


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil((percentile / 100.0) * len(ordered)) - 1
    return ordered[max(0, min(len(ordered) - 1, index))]


def _percent_within(errors: list[float], threshold: float) -> float | None:
    if not errors:
        return None
    return sum(1 for error in errors if error <= threshold) / len(errors) * 100.0


def _pstdev(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    return statistics.pstdev(values)
