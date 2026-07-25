# MonoRange AI Robustness Tests

Last updated: 2026-07-22

This checklist separates automated observations from hardware-dependent manual testing. A mock or
synthetic pass does not count as a physical-camera pass. No manual hardware scenario in this document
has been marked as passed unless it was actually performed.

## Scenario Matrix

| Scenario | Structured behavior | Automated observation | Manual status |
| --- | --- | --- | --- |
| No camera exists | `disconnected`, `camera_open_failed`, zero buffered frames | PASS: mocked open failures, backoff, retry, and clean stop | NOT RUN |
| Camera permission denied | `disconnected`, `camera_permission_denied` | PASS: mocked `PermissionError` remains isolated to capture thread | NOT RUN |
| Mobile browser permission denied | readable permission guidance; backend remains healthy | TypeScript-checked browser state mapping; browser permission requires manual interaction | NOT RUN |
| Camera disconnected during use | `disconnected`, read/open warning, stale detection expires | PASS: valid frames followed by failures release capture and stop republishing the selected face | NOT RUN |
| Camera returns an empty frame | `camera_empty_frame`, failure counters, no published frame | PASS: zero-sized NumPy frame rejected and capture released | NOT RUN |
| Browser frame upload stops | `disconnected`, `browser_frame_stale`, stale frame unavailable | PASS: deterministic timeout and recovery test | NOT RUN |
| Model file is missing | `detector_unavailable`, `face_detector_model_missing`; pose remains optional | PASS: metrics warning and detector state tested without loading a model | NOT RUN |
| One face | selected face and normal measurement state; no `multiple_faces` warning | PASS: detector selection and geometry unit tests | NOT RUN |
| Multiple faces | face count plus `multiple_faces`; configured selector chooses one | PASS: all selection modes and metrics warning tested | NOT RUN |
| Selected face disappears | `LOST`, `lost_face`, then stale values clear | PASS: deterministic state transition and detection-age gate | NOT RUN |
| Face partially leaves frame | `face_near_frame_boundary`; calibration rejects clipped positioning | PASS: boundary warning and calibration validation tests | NOT RUN |
| Face is very small | `face_too_small`, reduced quality; calibration can reject width | PASS: measurement and calibration tests | NOT RUN |
| Face is very close | `face_too_close`, reduced quality; geometry range validation remains active | PASS: oversized face warning test | NOT RUN |
| Face is strongly rotated | `high_yaw`; unsafe correction skipped | PASS: synthetic pose and extreme-yaw tests | NOT RUN |
| Dark environment | `frame_quality.warnings=[dark_environment]` | PASS: synthetic dark frame | NOT RUN |
| Strong backlighting | `frame_quality.warnings=[strong_backlighting]` | PASS: bright background/dark face synthetic frame | NOT RUN |
| Resolution changes | focal length scales and profile reports non-native use | PASS: geometry and calibration restart/scaling tests | NOT RUN |
| Mirrored preview enabled | CSS transform only; backend angle sign remains unmirrored | PASS: geometry convention test and frontend type/build check | NOT RUN |
| Backend restart | lifespan releases services; frontend WebSocket retries and refreshes REST state | PASS: repeated FastAPI lifespan test | NOT RUN |
| Frontend restart | hooks reload current REST state and reconnect WebSocket | Build/type checks only | NOT RUN |
| WebSocket disconnect | client snapshot clears, reconnect backoff starts; backend remains healthy | PASS: backend disconnect test; frontend logic type-checked | NOT RUN |
| Slow MJPEG client | pull-driven generator has no per-client queue; disconnect closes generator | PASS: delayed-consumer call count and disconnect tests | NOT RUN |
| Corrupt calibration JSON | file quarantined; API reports `corrupt_quarantined` and warning | PASS: storage and API tests | NOT RUN |
| Benchmark export failure | HTTP 503 with `{code: benchmark_export_failed, format}`; health remains available | PASS: injected export failure | NOT RUN |
| Repeated start and stop | idempotent states; `VideoCapture.release()` called | PASS: mocked repeated lifecycle test | NOT RUN |
| Ten-minute continuous operation | latest-frame capacity one; histories have fixed limits | PASS: accelerated 18,000-frame capacity test; wall-clock run not represented | NOT RUN |

## Bounded Resources

- Camera storage contains zero or one copied `FrameSnapshot`.
- Browser capture allows one in-flight upload and schedules the next capture only after completion.
- Detector FPS timestamps and measurement filter/jitter windows use bounded deques.
- Calibration accepted samples stop at `max(required * 2, required + 60)`.
- Benchmark samples use a 36,000-item deque and benchmark duration is limited to one hour. If the
  deque discards samples, the session publishes `benchmark_sample_limit_reached:<count>`.
- WebSocket state stores one current snapshot and one reconnect timer. Closing the socket clears the
  stale snapshot.
- MJPEG delivery is pull-driven and does not create a producer queue for slow clients.
- The live distance chart holds 38 points, rendered benchmark charts use bounded slices, and frontend
  application logs retain at most 500 entries.
- Camera, detector, pose, benchmark, WebSocket, and MJPEG resources have explicit stop/close paths.
  Calibration and benchmark JSON writes use temporary files and cleanup paths.

## Manual Hardware Checklist

Record the operating system, camera model, requested and actual resolution/FPS, model file versions,
active mode, and calibration profile before each run.

- [ ] Remove or disable every camera. Start capture and confirm the UI shows the open failure while
  health, settings, calibration profiles, and benchmark pages remain usable.
- [ ] Deny camera permission at OS level. Confirm a permission/open warning, backoff rather than a busy
  loop, and successful recovery after restoring permission and restarting capture.
- [ ] Disconnect a running USB camera. Confirm the displayed measurement becomes stale, then clears;
  reconnect it and verify capture recovery or a successful explicit restart.
- [ ] Run one-face, multiple-face, partial-frame, small-face, close-face, and strong-yaw cases. Record
  warnings, selected track continuity, and whether values clear when the selected person leaves.
- [ ] Test a dim room and a bright window behind the subject. Record luminance fields and warnings;
  do not treat these heuristic warnings as calibrated lux or HDR measurements.
- [ ] Change from the calibration resolution to at least one lower and one higher resolution. Confirm
  the profile is labelled as scaled and compare measurements against known distances.
- [ ] Enable mirrored preview and move physically left/right. Confirm the displayed video mirrors while
  API angle signs continue to follow the unmirrored coordinate convention.
- [ ] Restart the backend while the frontend remains open. Confirm health and WebSocket reconnect,
  settings/profile refresh, and no duplicated camera or inference threads.
- [ ] Restart the frontend while the backend and camera remain running. Confirm initial REST state,
  WebSocket updates, and MJPEG resume without starting a second camera pipeline.
- [ ] Throttle or pause one MJPEG client while another client and WebSocket remain active. Confirm the
  fast client and detector FPS are unaffected and process memory does not grow continuously.
- [ ] Force benchmark export/storage errors using a read-only or full target location. Confirm the
  structured error and that any previous export/session file remains readable.
- [ ] Run a physical webcam continuously for ten minutes. Record RSS and CPU once per minute, camera,
  detector and rendered FPS, latency, dropped frames, disconnects, and final resource release. This
  test is currently NOT RUN.

## Automated Commands

```powershell
cd backend
py -3.11 -m ruff format --check .
py -3.11 -m ruff check .
py -3.11 -m pytest

cd ../frontend
npm run lint
npm run build
```

Observed automated result on 2026-07-22: **110 backend tests passed**. Ruff formatting and lint checks,
the TypeScript type check, and the Vite production build also passed. Pytest reported one existing
Starlette/httpx deprecation warning. Hardware target metrics must be recorded from real benchmark
exports, never inferred from these tests.
