# Three-Minute Demo Script

## Pre-Demo Setup

- Start backend and frontend before judging.
- Confirm both model files expected for the demo are present.
- Confirm camera permission, selected camera, resolution, and lighting.
- Prepare one generic profile and one personalised profile at the same resolution.
- Place distance and lateral floor markers.
- Keep Accuracy Lab result fields blank until a real run completes.
- Do not use simulation mode during judging.

## 0:00-0:25: Problem

**Say:** "Most laptops have only one webcam, so they cannot directly measure depth. MonoRange AI estimates distance and horizontal position from one local camera using calibrated pinhole geometry. It exposes measurement quality, uncertainty, and failure states rather than presenting the estimate as exact depth."

**Show:** Live Estimation screen, local-processing message, system-ready indicator.

## 0:25-0:45: Generic Mode

**Do:** Start the camera with the generic profile or no personalised profile active.

**Say:** "This is the generic baseline. It uses an assumed face width, so the interface clearly recommends calibration. Frames and inference remain on this laptop."

**Show:** Annotated face, estimated distance, approximate horizontal deviation, likely range, and generic-calibration warning.

## 0:45-1:10: Personalised Calibration

**Do:** Open Calibration. Either show a prepared profile and its collection statistics or begin a short live collection and explain that production completion requires at least 60 valid samples. Activate the prepared personalised profile.

**Say:** "At a known distance, we collect stable face-width samples, reject outliers with median absolute deviation, and calculate focal length from the median. Profiles are tied to camera resolution and saved atomically."

**Show:** Accepted/rejected samples, quality, focal length, standard deviation, and active profile.

## 1:10-1:40: Distance and Direction

**Do:** Return to Live Estimation. Move from the farther marker to the closer marker, pause, then return. Move left and right of the camera centre line.

**Say:** "The estimate follows apparent face width. Horizontal angle comes from the face centre relative to the camera principal point, and lateral displacement combines that angle with distance. Geometry always uses the unmirrored frame."

**Show:** Metres, degrees, left/right direction, and likely range changing. Avoid quoting accuracy until the benchmark.

## 1:40-2:00: Yaw Guidance

**Do:** Face forward, turn to moderate yaw, then turn farther until correction is skipped or a warning appears.

**Say:** "The optional landmark service estimates pose at a lower frequency. A bounded cosine correction is applied only when pose is reliable and inside the safe yaw range. Otherwise, MonoRange keeps the basic estimate and explains why correction was skipped."

**Show:** "Yaw correction active", then face-forward or pose-unavailable guidance.

## 2:00-2:20: Raw Versus Filtered

**Do:** Toggle between raw and filtered values while making one small movement.

**Say:** "Raw geometry remains observable. The filtered value uses median and MAD rejection, EMA smoothing, optional Kalman filtering, and rate protection. The 15-second chart is bounded and does not grow indefinitely."

**Show:** Explicit raw/filtered label and both chart traces.

## 2:20-2:45: Real Benchmark

**Do:** Open Accuracy Lab, enter the measured ground truth and a short duration, then run one real benchmark. If a prepared real run is used, identify when and on which hardware it was collected.

**Say:** "Missing detections count against detection success but are not converted to zero error. JSON and CSV retain timestamped raw and filtered estimates so every summary metric can be recomputed."

**Show:** Actual completed MAE, angle error, detection rate, average FPS, and latency. If the run has no valid data, show the empty state and say so.

## 2:45-3:00: Honest Close

**Say:** "This is monocular estimation, so calibration, face-width assumptions, detector box stability, lighting, autofocus, and head pose all matter. It is not a depth sensor and no hardware result is claimed beyond the benchmark shown. The contribution is a local, measurable, failure-aware pipeline on ordinary webcam hardware."

**Show:** Performance Telemetry or the privacy message.

## Hardware Failure Fallback

If the judging laptop has no usable camera or model:

1. Do not enable simulation and present it as a real result.
2. Show the structured camera/model warning and explain graceful degradation.
3. Demonstrate the API health, calibration profile persistence, benchmark empty state, and automated test report.
4. State that live FPS and error metrics require hardware verification.

