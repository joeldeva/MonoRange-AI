from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from app.detection import FaceDetection
from app.measurement import FaceMeasurementResult

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]


@dataclass(frozen=True)
class AnnotationOverlay:
    selected_face: FaceDetection | None
    measurement: FaceMeasurementResult
    processing_mode: str
    camera_fps: float
    detector_fps: float
    rendered_fps: float


def render_annotated_frame(frame_bgr: np.ndarray, overlay: AnnotationOverlay) -> np.ndarray:
    output = frame_bgr.copy()
    if cv2 is None:
        return output

    height, width = output.shape[:2]
    camera_center = (width // 2, height // 2)
    gold = (89, 160, 197)
    white = (245, 245, 245)
    warning = (0, 190, 255)

    cv2.line(output, (camera_center[0], 0), (camera_center[0], height), gold, 1)
    cv2.line(output, (0, camera_center[1]), (width, camera_center[1]), (80, 80, 80), 1)
    cv2.circle(output, camera_center, 4, gold, -1)

    face = overlay.selected_face
    if face is not None:
        left = int(round(face.x))
        top = int(round(face.y))
        right = int(round(face.x + face.width))
        bottom = int(round(face.y + face.height))
        face_center = (int(round(face.center_x)), int(round(face.center_y)))
        cv2.rectangle(output, (left, top), (right, bottom), gold, 2)
        cv2.circle(output, face_center, 4, white, -1)
        cv2.line(output, camera_center, face_center, gold, 2)
        _text(output, f"conf {face.confidence:.2f}", (left, max(18, top - 8)), gold)

    measurement = overlay.measurement
    direction = _direction_label(measurement.lateral_offset_m)
    distance = _fmt_m(measurement.filtered_distance_m or measurement.yaw_corrected_distance_m)
    angle = _fmt_deg(measurement.filtered_angle_deg or measurement.angle_deg)
    quality = f"quality {measurement.quality_score:.0f}"
    mode = f"{overlay.processing_mode} mode"
    fps = (
        f"cam {overlay.camera_fps:.1f} | det {overlay.detector_fps:.1f} | "
        f"rend {overlay.rendered_fps:.1f} FPS"
    )

    lines = [
        f"distance {distance}",
        f"angle {angle} {direction}",
        quality,
        mode,
        fps,
    ]
    if measurement.active_warnings:
        lines.append("warn " + ", ".join(str(item) for item in measurement.active_warnings[:3]))
    for index, line in enumerate(lines):
        color = warning if line.startswith("warn ") else white
        _text(output, line, (12, 24 + index * 22), color)

    return output


def encode_jpeg(frame_bgr: np.ndarray, *, quality: int) -> bytes | None:
    if cv2 is None:
        return None
    safe_quality = max(30, min(95, int(quality)))
    ok, encoded = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), safe_quality])
    if not ok:
        return None
    return encoded.tobytes()


def _text(
    frame: np.ndarray, text: str, origin: tuple[int, int], color: tuple[int, int, int]
) -> None:
    assert cv2 is not None
    cv2.putText(frame, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(frame, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1, cv2.LINE_AA)


def _fmt_m(value: float | None) -> str:
    return "-- m" if value is None or not math.isfinite(value) else f"{value:.2f} m"


def _fmt_deg(value: float | None) -> str:
    return "-- deg" if value is None or not math.isfinite(value) else f"{value:.1f} deg"


def _direction_label(lateral_offset_m: float | None) -> str:
    if lateral_offset_m is None or not math.isfinite(lateral_offset_m):
        return "unknown"
    if abs(lateral_offset_m) <= 1e-3:
        return "center"
    return "right" if lateral_offset_m > 0 else "left"
