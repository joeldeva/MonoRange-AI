# Troubleshooting

## Backend Does Not Start

Confirm Python 3.11 and dependencies:

```powershell
py -3.11 --version
py -3.11 -m pip install -r backend\requirements.txt
cd backend
py -3.11 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

If port 8000 is occupied, select another port and update all three frontend URLs in `frontend/.env.local`.

## Detector Model Missing

Symptom: API is healthy, but metrics warn `face_detector_model_missing` and no face is measured.

```powershell
cd backend
python scripts/download_face_detector_model.py
```

Verify `backend/models/blaze_face_short_range.tflite` exists, then restart the backend. Models are intentionally not downloaded at startup.

## Pose Unavailable

Symptom: detection works and guidance says pose is unavailable.

```powershell
cd backend
python scripts/download_face_landmarker_model.py
```

Restart after confirming `backend/models/face_landmarker.task`. Pose remains optional.

## No Camera Listed or Permission Denied

- Close video-conferencing and browser applications that may hold the camera.
- Check operating-system privacy settings for desktop camera access.
- Try another camera index from `GET /api/cameras`.
- On Windows, verify camera access for desktop apps and try the MSMF/DShow fallback by restarting.
- Confirm the camera works in the operating-system camera application.

The backend should remain alive and report a structured camera state.

## Empty or Disconnected Camera

Use **Restart With Selection** or:

```powershell
Invoke-RestMethod -Method Post -ContentType application/json `
  -Body '{"index":0,"width":640,"height":480,"fps":30}' `
  http://127.0.0.1:8000/api/camera/restart
```

Inspect `GET /api/camera/status` for `last_error`, failures, negotiated dimensions, and thread state. The capture loop backs off after failures and should not busy-loop.

## Frontend Says Backend Offline

Check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
Get-Content frontend\.env.local
```

Expected local values:

```text
VITE_REST_API_BASE_URL=http://127.0.0.1:8000
VITE_WS_URL=ws://127.0.0.1:8000/ws/metrics
VITE_MJPEG_STREAM_URL=http://127.0.0.1:8000/api/stream/mjpeg
```

Restart Vite after changing environment files. WebSocket reconnection uses exponential backoff.

## MJPEG Does Not Render

- Open `http://127.0.0.1:8000/api/stream/mjpeg` directly.
- Confirm the camera is running and `frontend/.env.local` uses `/api/stream/mjpeg`.
- Check that REST and MJPEG host/port match the backend.
- A blank fallback stream with no real frame is expected; snapshot export instead returns structured `409 snapshot_unavailable`.

## Calibration Will Not Complete

Review the latest rejection reason:

- `not_exactly_one_face`: leave one person in frame.
- `low_confidence`: improve light and reduce blur.
- `face_not_fully_in_frame`: move the full face inside the frame.
- `face_width_too_small`: move closer.
- `excessive_head_rotation`: face forward.
- `unstable_face`: keep still.
- `insufficient_valid_samples`: continue until enough samples remain after MAD rejection.

## Corrupt Calibration JSON

The store quarantines corrupt data as `calibration_profiles.json.corrupt` and loads no profiles. Preserve the quarantined file for diagnosis, then recalibrate. Do not rename it back without validating its JSON structure.

## Benchmark Export Fails

- Confirm `backend/data/benchmarks` is writable.
- Check disk space and file permissions.
- Inspect the session warnings for `benchmark_persistence_failed`.
- The API returns structured `503 benchmark_export_failed` instead of terminating the server.

Do not reconstruct missing samples or substitute zeros.

## Checks

```powershell
cd backend
py -3.11 -m ruff format --check .
py -3.11 -m ruff check .
py -3.11 -m pytest

cd ..\frontend
npm run lint
npm run build
```

Hardware scenarios that cannot be automated are listed in [ROBUSTNESS_TESTS.md](ROBUSTNESS_TESTS.md).
