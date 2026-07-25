# Algorithm

## Coordinate Convention

Geometry always uses the original, unmirrored camera frame:

- Origin: top-left pixel.
- Positive `x`: image-left to image-right.
- Positive horizontal angle and lateral offset: face is right of the principal point in the captured frame.
- Negative horizontal angle and lateral offset: face is left of the principal point.
- Mirrored preview is a CSS transform only. It does not change geometry signs.

## 1. Face Detection and Selection

MediaPipe Tasks Face Detector processes selected latest frames. Every raw box is clamped to the frame, and boxes with non-finite coordinates, non-positive area, or no intersection with the image are rejected.

Supported selection policies are largest face, highest confidence, nearest to centre, and persistent selected track. Persistence uses bounding-box intersection-over-union plus centre distance. It is continuity tracking, not biometric identity.

## 2. Face Centre

For bounding box `(x, y, w, h)`:

```text
u = x + w / 2
v = y + h / 2
```

## 3. Calibration and Resolution Scaling

At a known distance with known or assumed real face width:

```text
fx_calibration = measured_face_width_px * known_distance_m / real_face_width_m
```

When processing width differs from calibration width:

```text
fx_current = fx_calibration * current_frame_width_px / calibration_frame_width_px
```

The profile is marked as scaled. Height scaling is not used in the horizontal distance equation.

## 4. Distance

Basic pinhole estimate:

```text
distance_raw_m = fx_current * real_face_width_m / detected_face_width_px
```

This is sensitive to the face-width assumption and detector box behavior. It is an estimate, not direct depth sensing.

## 5. Pose and Optional Yaw Correction

The optional Face Landmarker supplies MediaPipe face landmarks. Six points are paired with a small canonical 3D face model:

- nose tip: landmark 1
- chin: 152
- left eye outer: 33
- right eye outer: 263
- left mouth: 61
- right mouth: 291

OpenCV `solvePnP` estimates a rotation vector, which is converted to yaw, pitch, and roll. Reprojection error contributes to pose confidence.

If pose is valid, confidence is sufficient, yaw is within the safe configured range, and correction is enabled:

```text
effective_face_width_m = real_face_width_m * cos(yaw_rad)
distance_corrected_m = fx_current * effective_face_width_m / detected_face_width_px
```

The cosine magnitude is bounded by `min_yaw_cosine` (default `0.2`). Correction is skipped for missing landmarks, low confidence, non-finite pose, excessive yaw, or `solvePnP` failure. Raw and corrected distance remain separate.

## 6. Horizontal Angle and Lateral Offset

```text
angle_rad = atan((u - principal_point_x_px) / fx_current)
angle_deg = angle_rad * 180 / pi
lateral_offset_m = distance_corrected_m * tan(angle_rad)
```

The principal point defaults to half the frame width when no independent intrinsic calibration is available.

## 7. Validation

Geometry rejects and returns an explicit reason for:

- non-finite input or result
- non-positive focal length
- non-positive detected or real face width
- invalid frame dimensions
- principal point outside the frame
- invalid distance limits
- corrected distance outside configured limits

Rejected fields are `null`; invalid values are never replaced with zero and APIs cannot emit NaN or infinity.

## 8. Stability Pipeline

Valid measurements pass through:

1. Configurable distance-range rejection.
2. Rolling median.
3. Median absolute deviation outlier rejection.
4. Exponential moving average.
5. Optional one-dimensional Kalman filter.
6. Maximum distance and angle rate-of-change protection.

Distance and angle use independent filter state. A single outlier should not create a large display jump, while sustained valid movement is allowed through the EMA and rate limiter.

## 9. Tracking State

```text
NO_FACE -> ACQUIRING -> TRACKING
                 |         |
                 v         v
              UNSTABLE <- LOST
```

- `NO_FACE`: no usable recent detection.
- `ACQUIRING`: valid samples are accumulating.
- `TRACKING`: stable measurements are published.
- `UNSTABLE`: detections exist but validation, jitter, or rate checks are poor.
- `LOST`: a previously tracked face disappeared; stale age is published briefly, then values clear.

## 10. Measurement Quality and Likely Range

Quality is bounded to `0..100` and combines detector confidence, calibration quality, face pixel width, boundary clipping, yaw, recent distance jitter, recent angle jitter, track continuity, and generic versus personalised calibration.

The likely lower and upper distance values use recent stable spread plus a configurable minimum uncertainty. They are an estimated operating range, not a statistical confidence interval.

## 11. Adaptive Mode

Adaptive mode evaluates camera FPS, detector FPS, inference latency, process CPU, face presence, continuity, yaw, face size, and recent dropped frames. It controls detector interval, landmark interval, annotation FPS, metric publish frequency, and JPEG quality within fixed bounds.

Hysteresis and a minimum time between changes prevent per-frame oscillation. Fast, Balanced, and Accurate modes bypass the scheduler immediately.

