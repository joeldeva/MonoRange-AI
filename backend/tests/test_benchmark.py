import json
import math
import tempfile
import time
from pathlib import Path

import pytest

from app.benchmark import (
    BenchmarkSample,
    BenchmarkService,
    BenchmarkState,
    BenchmarkTestCase,
    calculate_summary,
    ground_truth_angle_deg,
)


def test_ground_truth_angle_formula() -> None:
    assert ground_truth_angle_deg(1.0, 1.0) == pytest.approx(45.0)
    assert ground_truth_angle_deg(2.0, -1.0) == pytest.approx(math.degrees(math.atan2(-1, 2)))
    with pytest.raises(ValueError):
        ground_truth_angle_deg(0.0, 1.0)


def test_benchmark_metric_formulas_are_recomputed_from_samples() -> None:
    test_case = BenchmarkTestCase(
        ground_truth_distance_m=2.0,
        ground_truth_lateral_offset_m=0.0,
        ground_truth_angle_deg=0.0,
        lighting_label="bright",
        pose_label="front",
        selected_mode="Balanced",
        calibration_profile_id="p1",
        duration_seconds=10,
    )
    samples = [
        sample(filtered_distance=2.1, filtered_angle=1.0, fps=30, latency=10),
        sample(filtered_distance=1.8, filtered_angle=-2.0, fps=24, latency=30),
        sample(filtered_distance=2.4, filtered_angle=4.0, fps=20, latency=50),
        sample(filtered_distance=None, filtered_angle=None, valid=False, missing=True),
    ]

    summary = calculate_summary(
        session_id="s1",
        state=BenchmarkState.completed,
        test_case=test_case,
        samples=samples,
        started_at="start",
        ended_at="end",
    )

    distance_errors = [0.1, 0.2, 0.4]
    angle_errors = [1.0, 2.0, 4.0]
    assert summary.mean_absolute_distance_error_m == pytest.approx(sum(distance_errors) / 3)
    assert summary.median_absolute_distance_error_m == pytest.approx(0.2)
    assert summary.root_mean_squared_distance_error_m == pytest.approx(
        math.sqrt(sum(error * error for error in distance_errors) / 3)
    )
    assert summary.p95_absolute_distance_error_m == pytest.approx(0.4)
    assert summary.mean_absolute_angle_error_deg == pytest.approx(sum(angle_errors) / 3)
    assert summary.median_absolute_angle_error_deg == pytest.approx(2.0)
    assert summary.percent_within_0_50_m == pytest.approx(100.0)
    assert summary.percent_within_1_00_m == pytest.approx(100.0)
    assert summary.detection_success_rate == pytest.approx(3 / 4)
    assert summary.stationary_distance_jitter_m == pytest.approx(pstdev([2.1, 1.8, 2.4]))
    assert summary.stationary_angle_jitter_deg == pytest.approx(pstdev([1.0, -2.0, 4.0]))
    assert summary.average_fps == pytest.approx((30 + 24 + 20 + 30) / 4)
    assert summary.p05_fps == pytest.approx(20)
    assert summary.average_latency_ms == pytest.approx((10 + 30 + 50 + 12) / 4)
    assert summary.p95_latency_ms == pytest.approx(50)
    assert summary.missing_detection_count == 1
    assert summary.invalid_sample_count == 1


def test_missing_detections_reduce_detection_rate() -> None:
    test_case = BenchmarkTestCase(
        ground_truth_distance_m=1.0,
        ground_truth_lateral_offset_m=0.0,
        ground_truth_angle_deg=0.0,
        lighting_label="normal",
        pose_label="front",
        selected_mode="Fast",
        calibration_profile_id=None,
        duration_seconds=1,
    )
    summary = calculate_summary(
        session_id="s2",
        state=BenchmarkState.completed,
        test_case=test_case,
        samples=[
            sample(filtered_distance=1.0, filtered_angle=0.0),
            sample(filtered_distance=None, filtered_angle=None, valid=False, missing=True),
        ],
        started_at=None,
        ended_at=None,
    )

    assert summary.detection_success_rate == pytest.approx(0.5)
    assert summary.missing_detection_count == 1


def test_raw_and_filtered_samples_remain_distinguishable() -> None:
    item = sample(filtered_distance=1.1, filtered_angle=2.0, raw_distance=1.4, raw_angle=5.0)

    assert item.raw_distance_m == pytest.approx(1.4)
    assert item.filtered_distance_m == pytest.approx(1.1)
    assert item.raw_angle_deg == pytest.approx(5.0)
    assert item.filtered_angle_deg == pytest.approx(2.0)


def test_benchmark_runs_cannot_overlap() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = BenchmarkService(
            storage_dir=Path(temp_dir),
            sample_provider=lambda: sample(filtered_distance=1.0, filtered_angle=0.0),
            sample_hz=5,
        )
        test_case = BenchmarkTestCase(
            ground_truth_distance_m=1.0,
            ground_truth_lateral_offset_m=0.0,
            ground_truth_angle_deg=0.0,
            lighting_label="normal",
            pose_label="front",
            selected_mode="Balanced",
            calibration_profile_id=None,
            duration_seconds=1,
        )
        service.start(test_case)
        with pytest.raises(RuntimeError):
            service.start(test_case)
        service.stop()


def test_exported_metrics_can_be_recomputed_from_exported_samples() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        values = iter(
            [
                sample(filtered_distance=1.1, filtered_angle=1.0, raw_distance=1.2),
                sample(filtered_distance=None, filtered_angle=None, valid=False, missing=True),
            ]
        )
        service = BenchmarkService(
            storage_dir=Path(temp_dir),
            sample_provider=lambda: next(values),
            sample_hz=30,
        )
        test_case = BenchmarkTestCase(
            ground_truth_distance_m=1.0,
            ground_truth_lateral_offset_m=0.0,
            ground_truth_angle_deg=0.0,
            lighting_label="normal",
            pose_label="front",
            selected_mode="Balanced",
            calibration_profile_id=None,
            duration_seconds=0.08,
        )
        service.start(test_case)
        time.sleep(0.12)
        payload = json.loads(service.export_json())
        exported_samples = [
            BenchmarkSample(
                timestamp=item["timestamp"],
                elapsed_seconds=item["elapsed_seconds"],
                valid=item["valid"],
                raw_distance_m=item["raw_distance_m"],
                filtered_distance_m=item["filtered_distance_m"],
                raw_angle_deg=item["raw_angle_deg"],
                filtered_angle_deg=item["filtered_angle_deg"],
                lateral_offset_m=item["lateral_offset_m"],
                camera_fps=item["camera_fps"],
                detector_fps=item["detector_fps"],
                latency_ms=item["latency_ms"],
                confidence=item["confidence"],
                yaw_rad=item["yaw_rad"],
                warnings=tuple(item["warnings"]),
                missing_detection=item["missing_detection"],
                snapshot_path=item["snapshot_path"],
            )
            for item in payload["samples"]
        ]
        recomputed = calculate_summary(
            session_id=payload["session_id"],
            state=BenchmarkState(payload["state"]),
            test_case=test_case,
            samples=exported_samples,
            started_at=payload["summary"]["started_at"],
            ended_at=payload["summary"]["ended_at"],
        )

    assert payload["summary"]["mean_absolute_distance_error_m"] == pytest.approx(
        recomputed.mean_absolute_distance_error_m
    )
    assert payload["summary"]["detection_success_rate"] == pytest.approx(
        recomputed.detection_success_rate
    )


def test_benchmark_sample_history_is_bounded_and_warns(tmp_path: Path) -> None:
    class AdvancingClock:
        def __init__(self) -> None:
            self.value = 0.0

        def __call__(self) -> float:
            self.value += 0.01
            return self.value

    service = BenchmarkService(
        storage_dir=tmp_path,
        sample_provider=lambda: sample(filtered_distance=1.0, filtered_angle=0.0),
        sample_hz=30,
        sleep_fn=lambda _: None,
        clock_fn=AdvancingClock(),
        max_samples=3,
    )
    test_case = BenchmarkTestCase(
        ground_truth_distance_m=1.0,
        ground_truth_lateral_offset_m=0.0,
        ground_truth_angle_deg=0.0,
        lighting_label="normal",
        pose_label="front",
        selected_mode="Balanced",
        calibration_profile_id=None,
        duration_seconds=0.2,
    )

    service.start(test_case)
    deadline = time.monotonic() + 2.0
    while service.session().state == BenchmarkState.running and time.monotonic() < deadline:
        time.sleep(0.001)
    session = service.session()

    assert session.state == BenchmarkState.completed
    assert len(session.samples) == 3
    assert session.warnings
    assert session.warnings[0].startswith("benchmark_sample_limit_reached:")


def sample(
    *,
    filtered_distance: float | None,
    filtered_angle: float | None,
    raw_distance: float | None = None,
    raw_angle: float | None = None,
    valid: bool = True,
    missing: bool = False,
    fps: float = 30.0,
    latency: float | None = 12.0,
) -> BenchmarkSample:
    return BenchmarkSample(
        timestamp=1.0,
        elapsed_seconds=0.0,
        valid=valid,
        raw_distance_m=raw_distance if raw_distance is not None else filtered_distance,
        filtered_distance_m=filtered_distance,
        raw_angle_deg=raw_angle if raw_angle is not None else filtered_angle,
        filtered_angle_deg=filtered_angle,
        lateral_offset_m=0.0,
        camera_fps=fps,
        detector_fps=fps,
        latency_ms=latency,
        confidence=0.9 if valid else None,
        yaw_rad=0.0 if valid else None,
        warnings=(),
        missing_detection=missing,
    )


def pstdev(values: list[float]) -> float:
    mean = sum(values) / len(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))
