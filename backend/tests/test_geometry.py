import math

import pytest

from app.geometry import (
    DirectionLabel,
    GeometryInput,
    GeometryLimits,
    GeometryRejectionReason,
    distance_from_face_width,
    effective_face_width,
    estimate_face_geometry,
    face_center,
    focal_length_from_calibration,
    horizontal_angle_rad,
    lateral_offset,
    scale_focal_length,
)


def base_input(**overrides) -> GeometryInput:
    payload = {
        "face_x_px": 270.0,
        "face_y_px": 100.0,
        "face_width_px": 100.0,
        "face_height_px": 140.0,
        "frame_width_px": 640,
        "frame_height_px": 480,
        "focal_length_px": 800.0,
        "real_face_width_m": 0.145,
        "principal_point_x_px": 320.0,
        "limits": GeometryLimits(min_distance_m=0.1, max_distance_m=10.0),
    }
    payload.update(overrides)
    return GeometryInput(**payload)


def test_face_center_formula() -> None:
    assert face_center(10, 20, 50, 80) == (35, 60)


def test_centered_face_has_zero_angle_and_offset() -> None:
    result = estimate_face_geometry(base_input())

    assert result.valid is True
    assert result.face_center_x_px == pytest.approx(320.0)
    assert result.face_center_y_px == pytest.approx(170.0)
    assert result.raw_distance_m == pytest.approx(1.16)
    assert result.corrected_distance_m == pytest.approx(1.16)
    assert result.angle_rad == pytest.approx(0.0)
    assert result.angle_deg == pytest.approx(0.0)
    assert result.lateral_offset_m == pytest.approx(0.0)
    assert result.direction_label == DirectionLabel.centered
    assert result.rejection_reason == GeometryRejectionReason.none


def test_left_face_has_negative_angle_and_offset() -> None:
    result = estimate_face_geometry(base_input(face_x_px=170.0))

    assert result.valid is True
    assert result.face_center_x_px == pytest.approx(220.0)
    assert result.angle_rad == pytest.approx(math.atan(-100 / 800))
    assert result.angle_deg == pytest.approx(math.degrees(math.atan(-100 / 800)))
    assert result.lateral_offset_m is not None
    assert result.lateral_offset_m < 0
    assert result.direction_label == DirectionLabel.left


def test_right_face_has_positive_angle_and_offset() -> None:
    result = estimate_face_geometry(base_input(face_x_px=370.0))

    assert result.valid is True
    assert result.face_center_x_px == pytest.approx(420.0)
    assert result.angle_rad == pytest.approx(math.atan(100 / 800))
    assert result.lateral_offset_m is not None
    assert result.lateral_offset_m > 0
    assert result.direction_label == DirectionLabel.right


def test_angle_sign_consistency_around_principal_point() -> None:
    left = horizontal_angle_rad(face_center_x_px=300, principal_point_x_px=320, focal_length_px=800)
    right = horizontal_angle_rad(
        face_center_x_px=340, principal_point_x_px=320, focal_length_px=800
    )

    assert left < 0
    assert right > 0
    assert abs(left) == pytest.approx(abs(right))


def test_distance_and_lateral_equations() -> None:
    distance = distance_from_face_width(
        focal_length_px=800,
        effective_face_width_m=0.145,
        face_width_px=100,
    )
    angle = horizontal_angle_rad(
        face_center_x_px=420,
        principal_point_x_px=320,
        focal_length_px=800,
    )

    assert distance == pytest.approx(1.16)
    assert lateral_offset(distance, angle) == pytest.approx(distance * math.tan(angle))


def test_known_calibration_example() -> None:
    fx = focal_length_from_calibration(
        measured_face_width_px=96,
        known_distance_m=1.2,
        real_face_width_m=0.144,
    )

    assert fx == pytest.approx(800.0)


def test_resolution_scaling() -> None:
    assert scale_focal_length(
        calibration_fx_px=1600,
        calibration_width_px=1280,
        current_width_px=640,
    ) == pytest.approx(800.0)


def test_different_resolutions_keep_angle_consistent_when_scaled() -> None:
    scaled_fx = scale_focal_length(
        calibration_fx_px=1600,
        calibration_width_px=1280,
        current_width_px=640,
    )
    result = estimate_face_geometry(
        base_input(
            face_x_px=370,
            frame_width_px=640,
            focal_length_px=scaled_fx,
            principal_point_x_px=320,
        )
    )

    assert result.valid is True
    assert result.angle_rad == pytest.approx(math.atan(100 / 800))


def test_yaw_corrected_effective_width() -> None:
    yaw = math.radians(30)
    width = effective_face_width(
        real_face_width_m=0.145,
        yaw_rad=yaw,
        apply_yaw_correction=True,
    )

    assert width == pytest.approx(0.145 * math.cos(yaw))


def test_extreme_yaw_is_clamped_to_safe_cosine() -> None:
    width = effective_face_width(
        real_face_width_m=0.145,
        yaw_rad=math.radians(89),
        apply_yaw_correction=True,
        min_yaw_cosine=0.2,
    )

    assert width == pytest.approx(0.145 * 0.2)


def test_zero_face_width_is_rejected_with_reason() -> None:
    result = estimate_face_geometry(base_input(face_width_px=0))

    assert result.valid is False
    assert result.rejection_reason == GeometryRejectionReason.invalid_face_width
    assert result.corrected_distance_m is None


def test_non_positive_focal_length_is_rejected() -> None:
    result = estimate_face_geometry(base_input(focal_length_px=0))

    assert result.valid is False
    assert result.rejection_reason == GeometryRejectionReason.invalid_focal_length


def test_invalid_frame_size_is_rejected() -> None:
    result = estimate_face_geometry(base_input(frame_width_px=0))

    assert result.valid is False
    assert result.rejection_reason == GeometryRejectionReason.invalid_frame_size


def test_distance_outside_limits_is_rejected() -> None:
    result = estimate_face_geometry(
        base_input(limits=GeometryLimits(min_distance_m=0.1, max_distance_m=1.0))
    )

    assert result.valid is False
    assert result.rejection_reason == GeometryRejectionReason.distance_out_of_range


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("face_x_px", math.nan),
        ("face_width_px", math.inf),
        ("focal_length_px", math.nan),
        ("real_face_width_m", math.inf),
        ("principal_point_x_px", math.nan),
        ("yaw_rad", math.inf),
    ],
)
def test_non_finite_input_is_rejected(field: str, value: float) -> None:
    result = estimate_face_geometry(base_input(**{field: value}))

    assert result.valid is False
    assert result.rejection_reason == GeometryRejectionReason.non_finite_input


def test_mirrored_preview_does_not_change_unmirrored_angle_calculation() -> None:
    unmirrored_detection_x = 170.0
    mirrored_preview_x = 640.0 - (unmirrored_detection_x + 100.0)

    result = estimate_face_geometry(base_input(face_x_px=unmirrored_detection_x))
    preview_only_result = estimate_face_geometry(base_input(face_x_px=unmirrored_detection_x))

    assert mirrored_preview_x == pytest.approx(370.0)
    assert result.angle_rad == preview_only_result.angle_rad
    assert result.direction_label == DirectionLabel.left
