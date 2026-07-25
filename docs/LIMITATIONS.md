# Limitations

## Measurement Model

- MonoRange AI estimates depth from apparent face width. It does not observe physical depth directly.
- Real face width differs between people and depends on the chosen anatomical measurement convention.
- A personalised one-point calibration reduces systematic scale error but does not remove all perspective or detector error.
- The pinhole model does not currently apply full camera intrinsic and lens-distortion calibration.
- Principal point defaults to the frame centre unless supplied by a profile.

## Detection and Pose

- Bounding-box width can change with hair, facial expression, occlusion, detector updates, lighting, and image blur.
- Very small, clipped, very close, strongly rotated, or backlit faces can be rejected or unstable.
- Multiple faces require a selection policy; continuity tracking is not identity recognition.
- `solvePnP` uses a small canonical face model, not a person-specific 3D model.
- Cosine yaw correction is approximate and intentionally skipped outside reliability limits.
- The landmark model is optional. When absent, the basic estimate continues without pose correction.

## Camera and Platform

- Camera index availability and backend behavior differ across Windows, macOS, and Linux.
- Browser and operating-system camera permissions can block OpenCV.
- Requested resolution and FPS are advisory; webcams may negotiate different values.
- Autofocus, digital stabilization, digital zoom, and sensor crop can change effective focal length.
- Laptop power mode and thermal throttling can affect sustained FPS and latency.

## Calibration and Resolution

- Calibration is associated with camera index and resolution, but camera identity is currently represented by numeric index rather than a persistent hardware identifier.
- Focal length is scaled by width for resolution changes. This assumes proportional image scaling and may be wrong for sensor crop modes.
- Profiles are local JSON files without multi-user access control or encryption.
- A generic profile is an assumed baseline and should not support performance claims.

## Filtering and Uncertainty

- Filtering trades response speed for stability and can lag rapid genuine movement.
- Rate protection can temporarily reject very fast motion.
- The likely range is based on recent stable spread and a minimum floor. It is not a calibrated statistical confidence interval.
- Quality is a heuristic operating score, not probability of correctness.

## Benchmarking

- Benchmark quality depends on physical ground-truth measurement and protocol consistency.
- Stationary jitter is meaningful only for a genuinely stationary subject and camera.
- Benchmark samples are bounded at 36,000; older samples are discarded with a warning at the limit.
- Numeric samples and metadata are stored by default; face images are not.
- No controlled camera benchmark has been performed or committed. Result fields must remain blank until measured.

## Intended Use

MonoRange AI is a hackathon engineering prototype. It is not suitable for clinical, safety-critical, biometric identification, surveillance, or any use that requires certified distance accuracy.

