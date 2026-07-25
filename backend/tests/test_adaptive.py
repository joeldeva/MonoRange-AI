from __future__ import annotations

import math

from app.adaptive import (
    AdaptiveInputs,
    AdaptivePolicy,
    AdaptiveScheduler,
    OperatingModeController,
    SchedulerConfig,
)
from app.runtime import ProcessingMode, RuntimeSettings


def scheduler_inputs(**overrides) -> AdaptiveInputs:
    values = {
        "camera_fps": 30.0,
        "detector_fps": 30.0,
        "processing_latency_ms": 20.0,
        "cpu_utilisation_percent": 35.0,
        "tracking_stability": 0.7,
        "face_present": True,
        "face_lost": False,
        "recent_yaw_rad": 0.0,
        "face_size_ratio": 0.25,
        "recent_dropped_frames": 0,
    }
    values.update(overrides)
    return AdaptiveInputs(**values)


def enabled_scheduler() -> AdaptiveScheduler:
    scheduler = AdaptiveScheduler(SchedulerConfig(min_change_interval_s=3.0))
    scheduler.enable(now=0.0)
    return scheduler


def test_no_face_increases_detector_frequency() -> None:
    scheduler = enabled_scheduler()

    status = scheduler.evaluate(
        scheduler_inputs(face_present=False, face_lost=True, tracking_stability=0.0),
        now=3.0,
    )

    assert status.policy == AdaptivePolicy.search
    assert status.parameters.detector_frame_interval == 1
    assert "face is absent" in status.reason


def test_stable_track_reduces_landmark_frequency() -> None:
    scheduler = enabled_scheduler()

    status = scheduler.evaluate(
        scheduler_inputs(tracking_stability=0.95),
        now=3.0,
    )

    assert status.policy == AdaptivePolicy.stable_track
    assert status.parameters.landmark_frame_interval == 10
    assert status.parameters.detector_frame_interval == 2


def test_unstable_track_temporarily_increases_detector_frequency() -> None:
    scheduler = enabled_scheduler()
    stable = scheduler.evaluate(scheduler_inputs(tracking_stability=0.95), now=3.0)
    reacquiring = scheduler.evaluate(scheduler_inputs(tracking_stability=0.2), now=6.0)

    assert stable.parameters.detector_frame_interval == 2
    assert reacquiring.policy == AdaptivePolicy.reacquire
    assert reacquiring.parameters.detector_frame_interval == 1


def test_low_fps_high_latency_and_drops_reduce_expensive_operations() -> None:
    scheduler = enabled_scheduler()

    status = scheduler.evaluate(
        scheduler_inputs(
            camera_fps=18.0,
            detector_fps=8.0,
            processing_latency_ms=110.0,
            cpu_utilisation_percent=92.0,
            recent_dropped_frames=5,
        ),
        now=3.0,
    )

    assert status.policy == AdaptivePolicy.load_shed
    assert status.parameters.detector_frame_interval == 3
    assert status.parameters.landmark_frame_interval == 12
    assert status.parameters.annotation_fps == 10.0
    assert status.parameters.metric_publish_hz == 5.0
    assert status.parameters.jpeg_quality == 60
    assert "latest frames prioritised" in status.reason


def test_high_yaw_increases_landmark_frequency_when_load_is_healthy() -> None:
    scheduler = enabled_scheduler()

    status = scheduler.evaluate(
        scheduler_inputs(recent_yaw_rad=math.radians(25.0)),
        now=3.0,
    )

    assert status.policy == AdaptivePolicy.pose_focus
    assert status.parameters.landmark_frame_interval == 2


def test_scheduler_cooldown_prevents_per_frame_mode_changes() -> None:
    scheduler = enabled_scheduler()
    first = scheduler.evaluate(scheduler_inputs(tracking_stability=0.95), now=1.0)
    second = scheduler.evaluate(scheduler_inputs(tracking_stability=0.1), now=2.0)

    assert first.policy == AdaptivePolicy.balanced
    assert second.policy == AdaptivePolicy.balanced
    assert second.last_decision == "hold_for_hysteresis"
    assert second.time_since_last_change_s == 2.0


def test_load_hysteresis_requires_exit_thresholds() -> None:
    scheduler = enabled_scheduler()
    overloaded = scheduler.evaluate(
        scheduler_inputs(processing_latency_ms=100.0),
        now=3.0,
    )
    still_overloaded = scheduler.evaluate(
        scheduler_inputs(processing_latency_ms=65.0),
        now=6.0,
    )
    recovered = scheduler.evaluate(
        scheduler_inputs(processing_latency_ms=40.0, tracking_stability=0.7),
        now=9.0,
    )

    assert overloaded.policy == AdaptivePolicy.load_shed
    assert still_overloaded.policy == AdaptivePolicy.load_shed
    assert recovered.policy == AdaptivePolicy.balanced


def test_parameters_are_clamped_to_configured_bounds() -> None:
    scheduler = AdaptiveScheduler(
        SchedulerConfig(
            min_change_interval_s=0.0,
            detector_interval_bounds=(2, 2),
            landmark_interval_bounds=(4, 4),
            annotation_fps_bounds=(12.0, 12.0),
            metric_hz_bounds=(7.0, 7.0),
            jpeg_quality_bounds=(68, 68),
        )
    )

    status = scheduler.enable(now=0.0)

    assert status.parameters.detector_frame_interval == 2
    assert status.parameters.landmark_frame_interval == 4
    assert status.parameters.annotation_fps == 12.0
    assert status.parameters.metric_publish_hz == 7.0
    assert status.parameters.jpeg_quality == 68


def test_fixed_mode_disables_scheduler_immediately() -> None:
    now = [0.0]
    applied = []
    controller = OperatingModeController(
        scheduler=AdaptiveScheduler(SchedulerConfig(min_change_interval_s=3.0)),
        apply_parameters=applied.append,
        clock_fn=lambda: now[0],
    )
    runtime = RuntimeSettings(active_mode=ProcessingMode.adaptive)
    controller.set_mode(ProcessingMode.adaptive, runtime)
    now[0] = 3.0
    controller.evaluate(scheduler_inputs(tracking_stability=0.95))

    now[0] = 3.1
    fixed = controller.set_mode(ProcessingMode.fast, runtime)
    bypassed = controller.evaluate(
        scheduler_inputs(processing_latency_ms=200.0, recent_dropped_frames=20)
    )

    assert fixed.enabled is False
    assert fixed.parameters.detector_frame_interval == 2
    assert fixed.parameters.landmark_frame_interval == 10
    assert bypassed.parameters == fixed.parameters
    assert bypassed.last_decision == "fixed_mode_applied"
    assert applied[-1] == fixed.parameters


def test_same_inputs_produce_same_decision() -> None:
    inputs = scheduler_inputs(tracking_stability=0.2, face_size_ratio=0.08)
    first = enabled_scheduler().evaluate(inputs, now=3.0)
    second = enabled_scheduler().evaluate(inputs, now=3.0)

    assert first.policy == second.policy
    assert first.parameters == second.parameters
    assert first.reason == second.reason
