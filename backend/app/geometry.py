from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum


class GeometryRejectionReason(StrEnum):
    none = "none"
    non_finite_input = "non_finite_input"
    invalid_focal_length = "invalid_focal_length"
    invalid_face_width = "invalid_face_width"
    invalid_frame_size = "invalid_frame_size"
    invalid_real_face_width = "invalid_real_face_width"
    invalid_principal_point = "invalid_principal_point"
    distance_out_of_range = "distance_out_of_range"
    non_finite_result = "non_finite_result"


class DirectionLabel(StrEnum):
    left = "left"
    right = "right"
    centered = "centered"
    invalid = "invalid"


@dataclass(frozen=True)
class GeometryLimits:
    min_distance_m: float = 0.1
    max_distance_m: float = 10.0
    centered_epsilon_m: float = 1e-6
    min_yaw_cosine: float = 0.2


@dataclass(frozen=True)
class GeometryInput:
    face_x_px: float
    face_y_px: float
    face_width_px: float
    face_height_px: float
    frame_width_px: int
    frame_height_px: int
    focal_length_px: float
    real_face_width_m: float
    principal_point_x_px: float
    yaw_rad: float | None = None
    apply_yaw_correction: bool = False
    limits: GeometryLimits = GeometryLimits()


@dataclass(frozen=True)
class GeometryResult:
    raw_distance_m: float | None
    corrected_distance_m: float | None
    angle_rad: float | None
    angle_deg: float | None
    lateral_offset_m: float | None
    direction_label: DirectionLabel
    valid: bool
    rejection_reason: GeometryRejectionReason
    face_center_x_px: float | None
    face_center_y_px: float | None
    effective_face_width_m: float | None


def _finite(*values: float) -> bool:
    return all(math.isfinite(value) for value in values)


def _valid_distance(distance_m: float, limits: GeometryLimits) -> bool:
    return limits.min_distance_m <= distance_m <= limits.max_distance_m


def face_center(x_px: float, y_px: float, width_px: float, height_px: float) -> tuple[float, float]:
    if not _finite(x_px, y_px, width_px, height_px):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    return x_px + width_px / 2.0, y_px + height_px / 2.0


def distance_from_face_width(
    *,
    focal_length_px: float,
    effective_face_width_m: float,
    face_width_px: float,
) -> float:
    if not _finite(focal_length_px, effective_face_width_m, face_width_px):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    if focal_length_px <= 0:
        raise ValueError(GeometryRejectionReason.invalid_focal_length)
    if effective_face_width_m <= 0:
        raise ValueError(GeometryRejectionReason.invalid_real_face_width)
    if face_width_px <= 0:
        raise ValueError(GeometryRejectionReason.invalid_face_width)
    return focal_length_px * effective_face_width_m / face_width_px


def horizontal_angle_rad(
    *,
    face_center_x_px: float,
    principal_point_x_px: float,
    focal_length_px: float,
) -> float:
    if not _finite(face_center_x_px, principal_point_x_px, focal_length_px):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    if focal_length_px <= 0:
        raise ValueError(GeometryRejectionReason.invalid_focal_length)
    return math.atan((face_center_x_px - principal_point_x_px) / focal_length_px)


def lateral_offset(distance_m: float, angle_rad: float) -> float:
    if not _finite(distance_m, angle_rad):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    return distance_m * math.tan(angle_rad)


def focal_length_from_calibration(
    *,
    measured_face_width_px: float,
    known_distance_m: float,
    real_face_width_m: float,
) -> float:
    if not _finite(measured_face_width_px, known_distance_m, real_face_width_m):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    if measured_face_width_px <= 0:
        raise ValueError(GeometryRejectionReason.invalid_face_width)
    if known_distance_m <= 0:
        raise ValueError(GeometryRejectionReason.distance_out_of_range)
    if real_face_width_m <= 0:
        raise ValueError(GeometryRejectionReason.invalid_real_face_width)
    return measured_face_width_px * known_distance_m / real_face_width_m


def scale_focal_length(
    *,
    calibration_fx_px: float,
    calibration_width_px: int,
    current_width_px: int,
) -> float:
    if not _finite(calibration_fx_px, float(calibration_width_px), float(current_width_px)):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    if calibration_fx_px <= 0:
        raise ValueError(GeometryRejectionReason.invalid_focal_length)
    if calibration_width_px <= 0 or current_width_px <= 0:
        raise ValueError(GeometryRejectionReason.invalid_frame_size)
    return calibration_fx_px * current_width_px / calibration_width_px


def effective_face_width(
    *,
    real_face_width_m: float,
    yaw_rad: float | None,
    apply_yaw_correction: bool,
    min_yaw_cosine: float = 0.2,
) -> float:
    if not math.isfinite(real_face_width_m):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    if real_face_width_m <= 0:
        raise ValueError(GeometryRejectionReason.invalid_real_face_width)
    if not apply_yaw_correction or yaw_rad is None:
        return real_face_width_m
    if not math.isfinite(yaw_rad):
        raise ValueError(GeometryRejectionReason.non_finite_input)
    safe_cosine = max(min_yaw_cosine, abs(math.cos(yaw_rad)))
    return real_face_width_m * safe_cosine


def direction_from_offset(offset_m: float, centered_epsilon_m: float = 1e-6) -> DirectionLabel:
    if not math.isfinite(offset_m):
        return DirectionLabel.invalid
    if abs(offset_m) <= centered_epsilon_m:
        return DirectionLabel.centered
    return DirectionLabel.right if offset_m > 0 else DirectionLabel.left


def estimate_face_geometry(input_data: GeometryInput) -> GeometryResult:
    reason = _validate_input(input_data)
    if reason != GeometryRejectionReason.none:
        return _invalid_result(reason)

    try:
        center_x, center_y = face_center(
            input_data.face_x_px,
            input_data.face_y_px,
            input_data.face_width_px,
            input_data.face_height_px,
        )
        uncorrected_width_m = input_data.real_face_width_m
        corrected_width_m = effective_face_width(
            real_face_width_m=input_data.real_face_width_m,
            yaw_rad=input_data.yaw_rad,
            apply_yaw_correction=input_data.apply_yaw_correction,
            min_yaw_cosine=input_data.limits.min_yaw_cosine,
        )
        raw_distance_m = distance_from_face_width(
            focal_length_px=input_data.focal_length_px,
            effective_face_width_m=uncorrected_width_m,
            face_width_px=input_data.face_width_px,
        )
        corrected_distance_m = distance_from_face_width(
            focal_length_px=input_data.focal_length_px,
            effective_face_width_m=corrected_width_m,
            face_width_px=input_data.face_width_px,
        )
        angle = horizontal_angle_rad(
            face_center_x_px=center_x,
            principal_point_x_px=input_data.principal_point_x_px,
            focal_length_px=input_data.focal_length_px,
        )
        offset = lateral_offset(corrected_distance_m, angle)
        angle_degrees = math.degrees(angle)
    except ValueError as exc:
        return _invalid_result(GeometryRejectionReason(str(exc)))

    if not _finite(raw_distance_m, corrected_distance_m, angle, angle_degrees, offset):
        return _invalid_result(GeometryRejectionReason.non_finite_result)
    if not _valid_distance(corrected_distance_m, input_data.limits):
        return _invalid_result(GeometryRejectionReason.distance_out_of_range)

    return GeometryResult(
        raw_distance_m=raw_distance_m,
        corrected_distance_m=corrected_distance_m,
        angle_rad=angle,
        angle_deg=angle_degrees,
        lateral_offset_m=offset,
        direction_label=direction_from_offset(offset, input_data.limits.centered_epsilon_m),
        valid=True,
        rejection_reason=GeometryRejectionReason.none,
        face_center_x_px=center_x,
        face_center_y_px=center_y,
        effective_face_width_m=corrected_width_m,
    )


def _validate_input(input_data: GeometryInput) -> GeometryRejectionReason:
    values = (
        input_data.face_x_px,
        input_data.face_y_px,
        input_data.face_width_px,
        input_data.face_height_px,
        float(input_data.frame_width_px),
        float(input_data.frame_height_px),
        input_data.focal_length_px,
        input_data.real_face_width_m,
        input_data.principal_point_x_px,
        input_data.limits.min_distance_m,
        input_data.limits.max_distance_m,
        input_data.limits.centered_epsilon_m,
        input_data.limits.min_yaw_cosine,
    )
    if not _finite(*values):
        return GeometryRejectionReason.non_finite_input
    if input_data.yaw_rad is not None and not math.isfinite(input_data.yaw_rad):
        return GeometryRejectionReason.non_finite_input
    if input_data.frame_width_px <= 0 or input_data.frame_height_px <= 0:
        return GeometryRejectionReason.invalid_frame_size
    if input_data.focal_length_px <= 0:
        return GeometryRejectionReason.invalid_focal_length
    if input_data.face_width_px <= 0 or input_data.face_height_px <= 0:
        return GeometryRejectionReason.invalid_face_width
    if input_data.real_face_width_m <= 0:
        return GeometryRejectionReason.invalid_real_face_width
    if not 0 <= input_data.principal_point_x_px <= input_data.frame_width_px:
        return GeometryRejectionReason.invalid_principal_point
    if input_data.limits.min_distance_m <= 0 or input_data.limits.max_distance_m <= 0:
        return GeometryRejectionReason.distance_out_of_range
    if input_data.limits.min_distance_m > input_data.limits.max_distance_m:
        return GeometryRejectionReason.distance_out_of_range
    if not 0 < input_data.limits.min_yaw_cosine <= 1:
        return GeometryRejectionReason.non_finite_input
    return GeometryRejectionReason.none


def _invalid_result(reason: GeometryRejectionReason) -> GeometryResult:
    return GeometryResult(
        raw_distance_m=None,
        corrected_distance_m=None,
        angle_rad=None,
        angle_deg=None,
        lateral_offset_m=None,
        direction_label=DirectionLabel.invalid,
        valid=False,
        rejection_reason=reason,
        face_center_x_px=None,
        face_center_y_px=None,
        effective_face_width_m=None,
    )
