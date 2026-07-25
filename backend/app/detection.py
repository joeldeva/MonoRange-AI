from __future__ import annotations

import logging
import math
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)


class FaceSelectionMode(StrEnum):
    largest = "largest"
    highest_confidence = "highest_confidence"
    nearest_to_centre = "nearest_to_centre"
    persistent_track = "persistent_track"


@dataclass(frozen=True)
class FaceKeypoint:
    name: str
    x: float
    y: float


@dataclass(frozen=True)
class FaceDetection:
    x: float
    y: float
    width: float
    height: float
    center_x: float
    center_y: float
    confidence: float
    timestamp: float
    frame_width: int
    frame_height: int
    keypoints: tuple[FaceKeypoint, ...] = ()
    track_id: int | None = None
    yaw_rad: float | None = None

    @property
    def area(self) -> float:
        return self.width * self.height


@dataclass(frozen=True)
class DetectionResult:
    timestamp: float
    frame_width: int
    frame_height: int
    faces: tuple[FaceDetection, ...]
    selected_face: FaceDetection | None
    inference_time_ms: float


@dataclass(frozen=True)
class DetectorMetrics:
    inference_time_ms: float = 0.0
    detector_fps: float = 0.0
    success_rate: float = 0.0
    detected_faces: int = 0
    processed_frames: int = 0
    successful_frames: int = 0


class FaceDetector(ABC):
    @abstractmethod
    def detect(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> DetectionResult:
        raise NotImplementedError

    def close(self) -> None:
        return


class NullFaceDetector(FaceDetector):
    def detect(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> DetectionResult:
        frame_timestamp = timestamp if timestamp is not None else time.monotonic()
        height, width = frame_bgr.shape[:2]
        return DetectionResult(
            timestamp=frame_timestamp,
            frame_width=int(width),
            frame_height=int(height),
            faces=(),
            selected_face=None,
            inference_time_ms=0.0,
        )


def sanitize_face_detection(
    *,
    x: float,
    y: float,
    width: float,
    height: float,
    confidence: float,
    timestamp: float,
    frame_width: int,
    frame_height: int,
    keypoints: tuple[FaceKeypoint, ...] = (),
    track_id: int | None = None,
    yaw_rad: float | None = None,
) -> FaceDetection | None:
    values = (x, y, width, height, confidence, timestamp, float(frame_width), float(frame_height))
    if not all(math.isfinite(value) for value in values):
        return None
    if yaw_rad is not None and not math.isfinite(yaw_rad):
        return None
    if frame_width <= 0 or frame_height <= 0 or width <= 0 or height <= 0:
        return None

    left = max(0.0, min(float(frame_width), x))
    top = max(0.0, min(float(frame_height), y))
    right = max(0.0, min(float(frame_width), x + width))
    bottom = max(0.0, min(float(frame_height), y + height))
    clamped_width = right - left
    clamped_height = bottom - top
    if clamped_width <= 0 or clamped_height <= 0:
        return None

    safe_confidence = max(0.0, min(1.0, confidence))
    return FaceDetection(
        x=left,
        y=top,
        width=clamped_width,
        height=clamped_height,
        center_x=left + clamped_width / 2.0,
        center_y=top + clamped_height / 2.0,
        confidence=safe_confidence,
        timestamp=timestamp,
        frame_width=frame_width,
        frame_height=frame_height,
        keypoints=keypoints,
        track_id=track_id,
        yaw_rad=yaw_rad,
    )


def bbox_iou(a: FaceDetection, b: FaceDetection) -> float:
    left = max(a.x, b.x)
    top = max(a.y, b.y)
    right = min(a.x + a.width, b.x + b.width)
    bottom = min(a.y + a.height, b.y + b.height)
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    union = a.area + b.area - intersection
    if union <= 0:
        return 0.0
    return intersection / union


def center_distance(a: FaceDetection, b: FaceDetection) -> float:
    return math.hypot(a.center_x - b.center_x, a.center_y - b.center_y)


class FaceTrackManager:
    def __init__(
        self,
        *,
        iou_threshold: float = 0.25,
        center_distance_ratio: float = 0.35,
    ) -> None:
        self._iou_threshold = iou_threshold
        self._center_distance_ratio = center_distance_ratio
        self._tracked_face: FaceDetection | None = None
        self._next_track_id = 1

    def select(
        self,
        faces: tuple[FaceDetection, ...],
        mode: FaceSelectionMode,
        frame_width: int,
        frame_height: int,
    ) -> FaceDetection | None:
        if not faces:
            self._tracked_face = None
            return None

        if mode != FaceSelectionMode.persistent_track:
            return self._select_without_track(faces, mode, frame_width, frame_height)
        selected = self._select_persistent(faces, frame_width, frame_height)
        if selected is None:
            return None

        if self._matches_tracked(selected, frame_width, frame_height):
            track_id = self._tracked_face.track_id if self._tracked_face else self._next_track_id
        else:
            track_id = self._next_track_id
            self._next_track_id += 1
        selected_with_track = self._with_track_id(selected, track_id)
        self._tracked_face = selected_with_track
        return selected_with_track

    def _select_without_track(
        self,
        faces: tuple[FaceDetection, ...],
        mode: FaceSelectionMode,
        frame_width: int,
        frame_height: int,
    ) -> FaceDetection | None:
        if mode == FaceSelectionMode.highest_confidence:
            return max(faces, key=lambda face: face.confidence)
        if mode == FaceSelectionMode.nearest_to_centre:
            center_x = frame_width / 2.0
            center_y = frame_height / 2.0
            return min(
                faces,
                key=lambda face: math.hypot(face.center_x - center_x, face.center_y - center_y),
            )
        return max(faces, key=lambda face: face.area)

    def _select_persistent(
        self,
        faces: tuple[FaceDetection, ...],
        frame_width: int,
        frame_height: int,
    ) -> FaceDetection:
        if self._tracked_face is None:
            selected = self._select_without_track(
                faces,
                FaceSelectionMode.nearest_to_centre,
                frame_width,
                frame_height,
            )
            if selected is None:
                return faces[0]
            return selected

        diagonal = math.hypot(frame_width, frame_height)
        max_center_distance = diagonal * self._center_distance_ratio
        candidates = []
        for face in faces:
            iou = bbox_iou(self._tracked_face, face)
            distance = center_distance(self._tracked_face, face)
            if iou >= self._iou_threshold or distance <= max_center_distance:
                candidates.append((iou, -distance, face))
        if candidates:
            return max(candidates, key=lambda item: (item[0], item[1]))[2]
        return (
            self._select_without_track(
                faces,
                FaceSelectionMode.nearest_to_centre,
                frame_width,
                frame_height,
            )
            or faces[0]
        )

    def _matches_tracked(self, face: FaceDetection, frame_width: int, frame_height: int) -> bool:
        if self._tracked_face is None:
            return False
        diagonal = math.hypot(frame_width, frame_height)
        max_center_distance = diagonal * self._center_distance_ratio
        return (
            bbox_iou(self._tracked_face, face) >= self._iou_threshold
            or center_distance(self._tracked_face, face) <= max_center_distance
        )

    @staticmethod
    def _with_track_id(face: FaceDetection, track_id: int) -> FaceDetection:
        return FaceDetection(
            x=face.x,
            y=face.y,
            width=face.width,
            height=face.height,
            center_x=face.center_x,
            center_y=face.center_y,
            confidence=face.confidence,
            timestamp=face.timestamp,
            frame_width=face.frame_width,
            frame_height=face.frame_height,
            keypoints=face.keypoints,
            track_id=track_id,
            yaw_rad=face.yaw_rad,
        )


class DetectorMetricsTracker:
    def __init__(
        self, clock_fn: Callable[[], float] = time.monotonic, window_size: int = 60
    ) -> None:
        self._clock = clock_fn
        self._timestamps: deque[float] = deque(maxlen=window_size)
        self._processed_frames = 0
        self._successful_frames = 0
        self._latest_inference_time_ms = 0.0
        self._latest_detected_faces = 0

    def update(self, result: DetectionResult) -> DetectorMetrics:
        now = self._clock()
        self._timestamps.append(now)
        self._processed_frames += 1
        if result.faces:
            self._successful_frames += 1
        self._latest_inference_time_ms = result.inference_time_ms
        self._latest_detected_faces = len(result.faces)
        return self.snapshot()

    def snapshot(self) -> DetectorMetrics:
        detector_fps = 0.0
        if len(self._timestamps) >= 2:
            elapsed = self._timestamps[-1] - self._timestamps[0]
            if elapsed > 0:
                detector_fps = (len(self._timestamps) - 1) / elapsed
        success_rate = (
            self._successful_frames / self._processed_frames if self._processed_frames else 0.0
        )
        return DetectorMetrics(
            inference_time_ms=self._latest_inference_time_ms,
            detector_fps=detector_fps,
            success_rate=success_rate,
            detected_faces=self._latest_detected_faces,
            processed_frames=self._processed_frames,
            successful_frames=self._successful_frames,
        )


class MediaPipeFaceDetector(FaceDetector):
    def __init__(
        self,
        *,
        model_path: Path,
        min_detection_confidence: float = 0.5,
        selection_mode: FaceSelectionMode = FaceSelectionMode.largest,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.model_path = model_path
        self.min_detection_confidence = max(0.0, min(1.0, min_detection_confidence))
        self.selection_mode = selection_mode
        self._clock = clock_fn
        self._track_manager = FaceTrackManager()

        if not model_path.exists():
            raise FileNotFoundError(
                f"MediaPipe face detector model not found at {model_path}. "
                "Run backend/scripts/download_face_detector_model.py first."
            )

        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import (
            FaceDetector as TasksFaceDetector,
        )
        from mediapipe.tasks.python.vision import (
            FaceDetectorOptions,
            RunningMode,
        )

        options = FaceDetectorOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=RunningMode.IMAGE,
            min_detection_confidence=self.min_detection_confidence,
        )
        self._mp = mp
        self._detector = TasksFaceDetector.create_from_options(options)

    def detect(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> DetectionResult:
        frame_timestamp = timestamp if timestamp is not None else self._clock()
        height, width = frame_bgr.shape[:2]
        started = self._clock()
        rgb_frame = frame_bgr[:, :, ::-1].copy()
        mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb_frame)
        mp_result = self._detector.detect(mp_image)
        inference_time_ms = (self._clock() - started) * 1000.0

        faces: list[FaceDetection] = []
        for raw_detection in mp_result.detections:
            face = self._convert_detection(raw_detection, frame_timestamp, int(width), int(height))
            if face is not None:
                faces.append(face)

        face_tuple = tuple(faces)
        selected = self._track_manager.select(
            face_tuple,
            self.selection_mode,
            int(width),
            int(height),
        )
        return DetectionResult(
            timestamp=frame_timestamp,
            frame_width=int(width),
            frame_height=int(height),
            faces=face_tuple,
            selected_face=selected,
            inference_time_ms=inference_time_ms,
        )

    def close(self) -> None:
        self._detector.close()

    def _convert_detection(
        self,
        raw_detection,
        timestamp: float,
        frame_width: int,
        frame_height: int,
    ) -> FaceDetection | None:
        bbox = raw_detection.bounding_box
        confidence = 0.0
        if raw_detection.categories:
            confidence = float(raw_detection.categories[0].score)

        keypoints: list[FaceKeypoint] = []
        names = (
            "right_eye",
            "left_eye",
            "nose_tip",
            "mouth_center",
            "right_ear_tragion",
            "left_ear_tragion",
        )
        for index, keypoint in enumerate(raw_detection.keypoints or []):
            name = names[index] if index < len(names) else f"keypoint_{index}"
            keypoints.append(
                FaceKeypoint(
                    name=name,
                    x=float(keypoint.x) * frame_width,
                    y=float(keypoint.y) * frame_height,
                )
            )

        return sanitize_face_detection(
            x=float(bbox.origin_x),
            y=float(bbox.origin_y),
            width=float(bbox.width),
            height=float(bbox.height),
            confidence=confidence,
            timestamp=timestamp,
            frame_width=frame_width,
            frame_height=frame_height,
            keypoints=tuple(keypoints),
        )
