# Calibration

## Why Calibration Matters

Distance depends directly on focal length in pixels and assumed face width. A generic profile can demonstrate the pipeline, but it cannot account for a particular camera crop, resolution, autofocus behavior, or person's face width. Personalised calibration is recommended before reporting benchmark results.

The built-in fallback assumes a 60-degree horizontal field of view and a 0.145 m face width. It is assigned a deliberately low quality score of 25, contains zero accepted physical samples, and cannot be deleted. These are model assumptions, not measured camera properties. Activating a personalised profile replaces the fallback.

## Inputs

- Profile name
- Profile type: `generic` or `personalised`
- Camera index
- Camera resolution
- Real or assumed face width in metres
- Known camera-to-face distance in metres
- Principal point, normally frame centre
- Required valid sample count, default 60

Measure distance from the camera imaging plane as consistently as practical. Measure face width using one documented anatomical convention and reuse that convention for all sessions.

## Operator Procedure

1. Mount or stabilize the camera and disable application-level digital zoom.
2. Choose the exact resolution intended for the demonstration.
3. Place the face at the measured reference distance.
4. Use even frontal lighting with one person visible.
5. Keep the full face inside frame and look forward.
6. Enter profile name, face width, and known distance.
7. Start collection and remain still until at least 60 valid samples are accepted.
8. Watch rejected count and positioning guidance. Correct the condition rather than rushing collection.
9. Complete and save only when `can_complete` is true.
10. Review focal length, standard deviation, and quality score, then activate the profile.

## Sample Acceptance

A sample is accepted only when:

- a detection result exists
- exactly one face is visible
- the selected face exists
- confidence meets the configured threshold, default 0.7
- the complete box is inside the frame
- face width is at least the configured pixel minimum, default 20 px
- yaw is within the configured limit when pose is available
- the frame timestamp is new
- centre movement and width change are stable relative to the prior accepted face
- bounded sample capacity has not been reached

Rejection reasons are published for UI guidance. Missing detections are expected input, not exceptions.

## Robust Estimate

Given accepted widths `w_i`:

```text
median_width = median(w_i)
MAD = median(abs(w_i - median_width))
keep w_i when abs(w_i - median_width) <= 3.5 * MAD
fx = median(kept_widths) * known_distance_m / real_face_width_m
```

At least the required number of samples must remain after outlier rejection.

## Quality Score

The score is bounded to `0..100`:

```text
quality = 100 * (
    0.30 * sample_completeness
  + 0.30 * width_variation_score
  + 0.25 * mean_detector_confidence
  + 0.15 * rejection_score
)
```

It summarizes collection conditions. It is not a guarantee of distance accuracy.

## Resolution Association

Profiles store camera index, native width and height, focal length, and principal point. At a different processing width:

```text
effective_fx = profile_fx * current_width / profile_width
```

The API sets `scaled_from_native_resolution=true`. Native-resolution use is preferred for judging.

## Persistence and Recovery

Profiles are written to `backend/data/calibration_profiles.json` through a temporary file and atomic replacement. If saving fails, the previous file is restored where possible. Corrupt JSON is quarantined rather than overwritten, and the UI displays the storage warning.

## Generic Fallback

Generic mode uses an assumed face width and should always be labelled as such. Use it to explain the uncalibrated baseline, not to claim measured accuracy. Switch to a personalised active profile before a formal benchmark.
