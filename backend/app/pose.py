from __future__ import annotations

import logging
import math
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import numpy as np

from app.camera import CameraManager

logger = logging.getLogger(__name__)

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]


class PoseRejectionReason(StrEnum):
    none = "none"
    model_unavailable = "model_unavailable"
    landmarks_missing = "landmarks_missing"
    insufficient_landmarks = "insufficient_landmarks"
    solve_pnp_failed = "solve_pnp_failed"
    low_confidence = "low_confidence"
    non_finite_result = "non_finite_result"


@dataclass(frozen=True)
class HeadPoseResult:
    yaw_rad: float | None
    pitch_rad: float | None
    roll_rad: float | None
    confidence: float
    valid: bool
    rejection_reason: PoseRejectionReason
    timestamp: float
    frame_width: int
    frame_height: int


class FacePoseEstimator(ABC):
    @abstractmethod
    def estimate(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> HeadPoseResult:
        raise NotImplementedError

    def close(self) -> None:
        return


class NullFacePoseEstimator(FacePoseEstimator):
    def estimate(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> HeadPoseResult:
        height, width = frame_bgr.shape[:2]
        return HeadPoseResult(
            yaw_rad=None,
            pitch_rad=None,
            roll_rad=None,
            confidence=0.0,
            valid=False,
            rejection_reason=PoseRejectionReason.model_unavailable,
            timestamp=timestamp if timestamp is not None else time.monotonic(),
            frame_width=int(width),
            frame_height=int(height),
        )


# Landmark indices from MediaPipe Face Mesh topology:
# nose tip, chin, left eye outer, right eye outer, left mouth, right mouth.
POSE_LANDMARK_INDICES = (1, 152, 33, 263, 61, 291)
CANONICAL_FACE_MODEL_3D = np.array(
    [
        [0.0, 0.0, 0.0],
        [0.0, -63.0, -12.0],
        [-43.0, 32.0, -26.0],
        [43.0, 32.0, -26.0],
        [-28.0, -28.0, -24.0],
        [28.0, -28.0, -24.0],
    ],
    dtype=np.float64,
)


def estimate_pose_from_landmarks(
    *,
    landmarks_px: dict[int, tuple[float, float]],
    frame_width: int,
    frame_height: int,
    timestamp: float,
    min_confidence: float = 0.5,
) -> HeadPoseResult:
    if cv2 is None:
        return _invalid_pose(
            PoseRejectionReason.solve_pnp_failed, timestamp, frame_width, frame_height
        )
    if frame_width <= 0 or frame_height <= 0:
        return _invalid_pose(
            PoseRejectionReason.insufficient_landmarks, timestamp, frame_width, frame_height
        )
    if not all(index in landmarks_px for index in POSE_LANDMARK_INDICES):
        return _invalid_pose(
            PoseRejectionReason.insufficient_landmarks, timestamp, frame_width, frame_height
        )

    image_points = np.array(
        [landmarks_px[index] for index in POSE_LANDMARK_INDICES],
        dtype=np.float64,
    )
    if not np.isfinite(image_points).all():
        return _invalid_pose(
            PoseRejectionReason.non_finite_result, timestamp, frame_width, frame_height
        )

    focal = float(frame_width)
    camera_matrix = np.array(
        [
            [focal, 0.0, frame_width / 2.0],
            [0.0, focal, frame_height / 2.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    distortion = np.zeros((4, 1), dtype=np.float64)
    ok, rotation_vector, translation_vector = cv2.solvePnP(
        CANONICAL_FACE_MODEL_3D,
        image_points,
        camera_matrix,
        distortion,
        flags=cv2.SOLVEPNP_ITERATIVE,
    )
    if not ok:
        return _invalid_pose(
            PoseRejectionReason.solve_pnp_failed, timestamp, frame_width, frame_height
        )

    rotation_matrix, _ = cv2.Rodrigues(rotation_vector)
    pitch_rad, yaw_rad, roll_rad = rotation_matrix_to_euler(rotation_matrix)
    projected_points, _ = cv2.projectPoints(
        CANONICAL_FACE_MODEL_3D,
        rotation_vector,
        translation_vector,
        camera_matrix,
        distortion,
    )
    reprojection_error_px = float(
        np.sqrt(np.mean(np.sum((projected_points.reshape(-1, 2) - image_points) ** 2, axis=1)))
    )
    confidence = max(0.0, min(1.0, 1.0 - reprojection_error_px / 30.0))
    values = (yaw_rad, pitch_rad, roll_rad, confidence)
    if not all(math.isfinite(value) for value in values):
        return _invalid_pose(
            PoseRejectionReason.non_finite_result, timestamp, frame_width, frame_height
        )
    if confidence < min_confidence:
        return HeadPoseResult(
            yaw_rad=yaw_rad,
            pitch_rad=pitch_rad,
            roll_rad=roll_rad,
            confidence=confidence,
            valid=False,
            rejection_reason=PoseRejectionReason.low_confidence,
            timestamp=timestamp,
            frame_width=frame_width,
            frame_height=frame_height,
        )
    return HeadPoseResult(
        yaw_rad=yaw_rad,
        pitch_rad=pitch_rad,
        roll_rad=roll_rad,
        confidence=confidence,
        valid=True,
        rejection_reason=PoseRejectionReason.none,
        timestamp=timestamp,
        frame_width=frame_width,
        frame_height=frame_height,
    )


def rotation_matrix_to_euler(rotation_matrix: np.ndarray) -> tuple[float, float, float]:
    sy = math.sqrt(rotation_matrix[0, 0] ** 2 + rotation_matrix[1, 0] ** 2)
    singular = sy < 1e-6
    if not singular:
        pitch = math.atan2(rotation_matrix[2, 1], rotation_matrix[2, 2])
        yaw = math.atan2(-rotation_matrix[2, 0], sy)
        roll = math.atan2(rotation_matrix[1, 0], rotation_matrix[0, 0])
    else:
        pitch = math.atan2(-rotation_matrix[1, 2], rotation_matrix[1, 1])
        yaw = math.atan2(-rotation_matrix[2, 0], sy)
        roll = 0.0
    return pitch, yaw, roll


class MediaPipeFacePoseEstimator(FacePoseEstimator):
    def __init__(
        self,
        *,
        model_path: Path,
        min_pose_confidence: float = 0.5,
    ) -> None:
        if not model_path.exists():
            raise FileNotFoundError(
                f"MediaPipe face landmarker model not found at {model_path}. "
                "Download it manually before enabling pose estimation."
            )
        self._min_pose_confidence = min_pose_confidence
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import (
            FaceLandmarker,
            FaceLandmarkerOptions,
            RunningMode,
        )

        self._mp = mp
        options = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=RunningMode.IMAGE,
            num_faces=1,
        )
        self._landmarker = FaceLandmarker.create_from_options(options)

    def estimate(self, frame_bgr: np.ndarray, timestamp: float | None = None) -> HeadPoseResult:
        frame_timestamp = timestamp if timestamp is not None else time.monotonic()
        height, width = frame_bgr.shape[:2]
        rgb_frame = frame_bgr[:, :, ::-1].copy()
        mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb_frame)
        result = self._landmarker.detect(mp_image)
        if not result.face_landmarks:
            return _invalid_pose(
                PoseRejectionReason.landmarks_missing, frame_timestamp, width, height
            )
        landmarks = result.face_landmarks[0]
        landmarks_px = {
            index: (float(landmarks[index].x) * width, float(landmarks[index].y) * height)
            for index in POSE_LANDMARK_INDICES
            if index < len(landmarks)
        }
        return estimate_pose_from_landmarks(
            landmarks_px=landmarks_px,
            frame_width=int(width),
            frame_height=int(height),
            timestamp=frame_timestamp,
            min_confidence=self._min_pose_confidence,
        )

    def close(self) -> None:
        self._landmarker.close()


class FacePoseService:
    def __init__(
        self,
        *,
        camera_manager: CameraManager,
        estimator: FacePoseEstimator | None = None,
        every_n_frames: int = 5,
        sleep_fn: Callable[[float], None] = time.sleep,
        idle_sleep_seconds: float = 0.01,
    ) -> None:
        self._camera_manager = camera_manager
        self._estimator = estimator or NullFacePoseEstimator()
        self._every_n_frames = max(1, every_n_frames)
        self._sleep = sleep_fn
        self._idle_sleep_seconds = idle_sleep_seconds
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._latest_pose: HeadPoseResult | None = None
        self._last_frame_sequence: int | None = None
        self._processed_frames = 0
        self._state = "stopped"

    def set_estimator(self, estimator: FacePoseEstimator) -> None:
        with self._lock:
            old = self._estimator
            self._estimator = estimator
        old.close()

    def set_frame_interval(self, interval: int) -> None:
        with self._lock:
            self._every_n_frames = max(1, int(interval))

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._state = "running"
            self._thread = threading.Thread(
                target=self._run, name="monorange-face-pose", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._state = "stopping"
            self._stop_event.set()
            thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2.0)
        with self._lock:
            self._thread = None
            self._state = "stopped"
        self._estimator.close()

    def latest_pose(self) -> HeadPoseResult | None:
        with self._lock:
            return self._latest_pose

    def status(self) -> dict:
        with self._lock:
            return {
                "state": self._state,
                "estimator_loaded": not isinstance(self._estimator, NullFacePoseEstimator),
                "every_n_frames": self._every_n_frames,
                "processed_frames": self._processed_frames,
                "last_frame_sequence": self._last_frame_sequence,
                "latest_pose": self._latest_pose,
            }

    def _run(self) -> None:
        while not self._stop_event.is_set():
            snapshot = self._camera_manager.latest_frame()
            if snapshot is None:
                self._sleep(self._idle_sleep_seconds)
                continue
            if snapshot.sequence == self._last_frame_sequence:
                self._sleep(self._idle_sleep_seconds)
                continue
            with self._lock:
                every_n_frames = self._every_n_frames
            if snapshot.sequence % every_n_frames != 0:
                self._last_frame_sequence = snapshot.sequence
                self._sleep(self._idle_sleep_seconds)
                continue
            try:
                pose = self._estimator.estimate(snapshot.frame, timestamp=snapshot.timestamp)
            except Exception:
                logger.exception("face_pose_estimation_failed")
                pose = _invalid_pose(
                    PoseRejectionReason.solve_pnp_failed,
                    snapshot.timestamp,
                    snapshot.width,
                    snapshot.height,
                )
            with self._lock:
                self._latest_pose = pose
                self._last_frame_sequence = snapshot.sequence
                self._processed_frames += 1


def _invalid_pose(
    reason: PoseRejectionReason,
    timestamp: float,
    frame_width: int,
    frame_height: int,
) -> HeadPoseResult:
    return HeadPoseResult(
        yaw_rad=None,
        pitch_rad=None,
        roll_rad=None,
        confidence=0.0,
        valid=False,
        rejection_reason=reason,
        timestamp=timestamp,
        frame_width=int(frame_width),
        frame_height=int(frame_height),
    )
