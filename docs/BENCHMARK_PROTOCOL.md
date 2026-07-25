# Benchmark Protocol

## Purpose

This protocol produces reproducible local measurements without inventing results. It separates detection availability from estimation error and preserves raw samples for recomputation.

## Required Equipment

- Judging laptop and webcam used for the demo
- Stable camera mount or fixed laptop position
- Tape measure or laser distance meter
- Floor markers for camera-plane distance and lateral offset
- Consistent face-width measurement convention
- Notes for lighting, pose, mode, resolution, and active calibration profile

## Preflight

1. Record camera model, index, resolution, requested FPS, operating system, and power mode.
2. Download the detector model and optional landmark model.
3. Warm up the camera for at least one minute.
4. Create and activate a personalised profile at the benchmark resolution.
5. Confirm the raw/filtered display, profile ID, mode, and no unexpected warnings.
6. Do not enable UI simulation mode.
7. Leave snapshot saving disabled unless participants have explicitly agreed.

## Ground Truth

Distance is measured perpendicular from the camera imaging plane to the selected face reference plane. Lateral offset is measured from the camera optical centre line, with right positive and left negative in the unmirrored camera coordinate convention.

```text
ground_truth_angle_deg = degrees(atan2(lateral_offset_m, distance_m))
```

Document the physical measurement method in session notes.

## Suggested Test Matrix

Run at least three repetitions per cell. Add rows rather than replacing failed runs.

| Distance (m) | Lateral offset (m) | Lighting | Pose | Mode | Profile | Run 1 | Run 2 | Run 3 |
|---:|---:|---|---|---|---|---|---|---|
| 0.50 | 0.00 | normal | frontal |  |  |  |  |  |
| 1.00 | 0.00 | normal | frontal |  |  |  |  |  |
| 1.50 | 0.00 | normal | frontal |  |  |  |  |  |
| 2.00 | 0.00 | normal | frontal |  |  |  |  |  |
| 3.00 | 0.00 | normal | frontal |  |  |  |  |  |
| 1.50 | -0.50 | normal | frontal |  |  |  |  |  |
| 1.50 | 0.50 | normal | frontal |  |  |  |  |  |
| 1.50 | 0.00 | dim | frontal |  |  |  |  |  |
| 1.50 | 0.00 | normal | moderate yaw |  |  |  |  |  |

## Run Procedure

1. Enter ground-truth distance and lateral offset.
2. Enter concise lighting and pose labels.
3. Confirm selected mode and active profile.
4. Choose duration. Use at least 30 seconds for stationary jitter reporting.
5. Start one run; overlapping runs are rejected.
6. Keep the intended pose and location fixed unless this is a movement test.
7. Allow the run to complete. Do not discard runs because the result is unfavorable.
8. Export JSON and CSV immediately.
9. Record warnings and any protocol deviation.
10. Reset only after exports are verified.

## Metrics

For valid filtered estimates `p_i`, ground truth `g`, and absolute errors `e_i = abs(p_i - g)`:

```text
MAE = mean(e_i)
Median absolute error = median(e_i)
RMSE = sqrt(mean(e_i^2))
P95 absolute error = nearest-rank percentile(e_i, 95)
Within 0.50 m = 100 * count(e_i <= 0.50) / count(e_i)
Within 1.00 m = 100 * count(e_i <= 1.00) / count(e_i)
Detection success rate = valid samples / all timestamped samples
Stationary jitter = population standard deviation(filtered estimates)
```

Angle metrics use the same absolute-error definitions in degrees. FPS uses positive detector FPS samples. Latency uses finite available latency samples. The 5th and 95th percentiles use nearest-rank selection.

Invalid and missing detections are excluded from distance/angle error calculations but remain in total sample count and detection success rate.

## Export Recalculation

The JSON export contains the test case, summary, warnings, and every retained sample. CSV contains timestamped samples. Recompute summary values from JSON samples and compare with the exported summary before publishing results. Raw and filtered fields must remain separate.

The recorder is capped at 36,000 samples. A warning reports discarded samples if that bound is reached.

## Competition Results

Leave this section blank until the protocol is executed on the competition hardware.

| Metric | Generic profile | Personalised profile | Notes |
|---|---:|---:|---|
| Mean absolute distance error (m) |  |  |  |
| Median absolute distance error (m) |  |  |  |
| RMSE distance (m) |  |  |  |
| P95 absolute distance error (m) |  |  |  |
| Mean absolute angle error (deg) |  |  |  |
| Detection success rate (%) |  |  |  |
| Average detector FPS |  |  |  |
| P05 detector FPS |  |  |  |
| Average latency (ms) |  |  |  |
| P95 latency (ms) |  |  |  |

