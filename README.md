# MonoRange AI

MonoRange AI estimates a person's distance from a webcam, approximate horizontal deviation, and lateral displacement using one monocular camera. It is a local hackathon prototype built with React, TypeScript, Vite, FastAPI, OpenCV, and MediaPipe Tasks.

> Status: the software pipeline and automated tests are implemented. Competition performance targets are not measured results. Hardware benchmark fields remain blank until a controlled webcam evaluation is performed.

## Problem Statement

Most laptops have a webcam but no depth sensor. Applications that need approximate user position often require stereo cameras, cloud inference, or special hardware. MonoRange AI explores how far calibrated monocular geometry can go with hardware people already have, while exposing uncertainty and failure states instead of presenting estimates as exact depth.

## Solution Overview

1. OpenCV captures webcam frames on a dedicated thread.
2. A capacity-one latest-frame buffer drops obsolete work.
3. MediaPipe Face Detector returns clamped face boxes and optional keypoints.
4. Optional MediaPipe Face Landmarker plus OpenCV `solvePnP` estimates head pose.
5. Calibrated pinhole geometry estimates distance, angle, and lateral offset on the unmirrored frame.
6. Validation, outlier rejection, smoothing, and a state machine stabilize published values.
7. FastAPI publishes an annotated MJPEG stream, typed REST resources, and aggregated WebSocket metrics.
8. The Stitch-generated React interface displays live measurements, calibration, benchmarking, and telemetry.

## Key Differentiators

- One ordinary webcam; no stereo or depth sensor.
- Local processing with no cloud inference.
- Latest-frame processing instead of an accumulating frame queue.
- Raw and filtered estimates remain separately observable.
- Personalised calibration is resolution-aware and atomically persisted.
- Pose correction is optional, bounded, and skipped when reliability checks fail.
- Empty, stale, invalid, and disconnected states are explicit; APIs do not emit NaN or infinity.
- Built-in benchmark exports preserve samples so reported metrics can be recomputed.
- Fast, Balanced, Accurate, and hysteresis-controlled Adaptive modes.

## Architecture

```mermaid
flowchart LR
    CAM[OpenCV Camera Thread] -->|latest copied frame, capacity 1| BUF[Latest Frame Buffer]
    BUF --> DET[MediaPipe Face Detector]
    BUF --> POSE[Optional Face Landmarker + solvePnP]
    DET --> TRACK[Selection + Track Continuity]
    TRACK --> GEO[Validated Geometry]
    POSE --> GEO
    CAL[Calibration Profiles JSON] --> GEO
    GEO --> FILTER[Stability + Quality Pipeline]
    FILTER --> METRICS[Typed Metrics Snapshot]
    BUF --> ANNOTATE[Annotation Renderer]
    FILTER --> ANNOTATE
    ANNOTATE --> MJPEG[Annotated MJPEG / Snapshot]
    METRICS --> REST[FastAPI REST]
    METRICS --> WS[WebSocket, aggregated]
    REST --> UI[React + TypeScript UI]
    WS --> UI
    MJPEG --> UI
    FILTER --> BENCH[Bounded Benchmark Recorder]
    BENCH --> STORE[JSON / CSV]
```

Detailed ownership and lifecycle notes are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Mathematical Model

For a detected face box `(x, y, w, h)`:

```text
face_center_x_px = x + w / 2
distance_m = focal_length_px * effective_face_width_m / detected_face_width_px
horizontal_angle_rad = atan((face_center_x_px - principal_point_x_px) / focal_length_px)
horizontal_angle_deg = horizontal_angle_rad * 180 / pi
lateral_offset_m = distance_m * tan(horizontal_angle_rad)
focal_length_px = measured_face_width_px * known_distance_m / real_face_width_m
scaled_fx = calibration_fx * current_width / calibration_width
effective_face_width_m = real_face_width_m * cos(yaw_rad)
```

Yaw correction is applied only after pose validation and uses a bounded cosine. See [docs/ALGORITHM.md](docs/ALGORITHM.md) for conventions, validation, filtering, and limitations.

## Requirements

- Python 3.11
- Node.js 20 or newer with npm
- A local webcam for live operation
- Windows, macOS, or Linux with OpenCV camera support
- Internet access once if using the model download scripts

## Installation

```powershell
git clone <repository-url>
cd Hackatronixs

py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt

cd frontend
npm ci
cd ..
```

On macOS/Linux, activate with `source .venv/bin/activate` and use `/` path separators.

Copy configuration examples only when overrides are needed:

```powershell
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env.local
```

The example files contain local URLs and non-secret defaults only.

## Model Setup

Models are never downloaded during application startup. From `backend/`:

```powershell
python scripts/download_face_detector_model.py
python scripts/download_face_landmarker_model.py
```

Expected files:

- `backend/models/blaze_face_short_range.tflite` is required for face detection.
- `backend/models/face_landmarker.task` is optional and enables pose estimation.

The application remains available when a model is absent and publishes a structured warning. Without the detector model, it cannot produce face measurements.

## Run Backend

```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Health: `http://127.0.0.1:8000/api/health`
- OpenAPI: `http://127.0.0.1:8000/docs`
- MJPEG: `http://127.0.0.1:8000/api/stream/mjpeg`
- Metrics WebSocket: `ws://127.0.0.1:8000/ws/metrics`

## Run Frontend

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. For a production bundle:

```powershell
npm run build
npm run preview -- --host 127.0.0.1
```

## Mobile and LAN Use

Build the frontend, then start FastAPI on all network interfaces. FastAPI serves `frontend/dist` at the same origin as REST, MJPEG, and WebSocket traffic:

```powershell
cd frontend
npm run build

cd ..\backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The live screen offers three capture paths:

- **This device - front/rear camera with browser-local estimation** uses the phone or laptop browser camera and runs the MediaPipe web Face Detector directly in the browser when the FastAPI backend is unavailable. This is the resilient Vercel path for phones.
- **This device - front/rear camera with paired backend** uses the browser camera and, when the backend is reachable, uploads JPEG-compressed frames one at a time to the paired FastAPI process. The backend frame buffer remains capacity one.
- **Backend camera** uses OpenCV `VideoCapture` on the machine running FastAPI. This remains the recommended path for the fully local judging setup.

For trusted-LAN access, find the laptop Wi-Fi IPv4 address with `Get-NetIPAddress -AddressFamily IPv4`, then open `http://<laptop-ip>:8000` on another device. Allow Python through Windows Firewall for private networks if prompted. Plain LAN HTTP can view and control the backend camera, but phone-camera permission normally requires HTTPS.

## Calibration

1. Start the camera at the resolution intended for use.
2. Open **Calibration** and choose camera and resolution.
3. Enter a measured face width, known camera-to-face distance, and profile name.
4. Face forward, remain still, keep one complete face in frame, and collect at least 60 accepted samples.
5. Review rejected samples, focal length, standard deviation, and calibration quality.
6. Save only when backend validation allows completion, then activate the profile.

The median accepted face width is used after MAD outlier rejection. A profile used at a different width scales focal length and is flagged as scaled. See [docs/CALIBRATION.md](docs/CALIBRATION.md).

## Benchmarking

1. Calibrate and activate the intended profile.
2. Measure ground-truth camera-plane distance and lateral offset independently.
3. Open **Accuracy Lab**, enter the test conditions, mode, duration, and notes.
4. Keep the subject stationary for a stationary case and start one benchmark run.
5. Stop or allow completion; missing detections remain counted but are excluded from estimate-error calculations.
6. Export both JSON and CSV. Recompute metrics from the exported samples before making claims.

No face images are stored by default. See [docs/BENCHMARK_PROTOCOL.md](docs/BENCHMARK_PROTOCOL.md).

## Expected Directory Structure

```text
Hackatronixs/
|-- README.md
|-- AGENTS.md
|-- .env.example
|-- backend/
|   |-- app/                 # FastAPI and CV modules
|   |-- tests/               # automated backend tests
|   |-- scripts/             # manual model download scripts
|   |-- models/              # ignored local model assets
|   |-- data/                # ignored runtime JSON/CSV/log data
|   |-- pyproject.toml
|   `-- requirements.txt
|-- frontend/
|   |-- src/                 # Stitch UI and typed integration
|   |-- .env.example
|   |-- package.json
|   `-- vite.config.ts
`-- docs/
    |-- ARCHITECTURE.md
    |-- ALGORITHM.md
    |-- CALIBRATION.md
    |-- BENCHMARK_PROTOCOL.md
    |-- DEMO_SCRIPT.md
    |-- LIMITATIONS.md
    |-- ROBUSTNESS_TESTS.md
    `-- TROUBLESHOOTING.md
```

## Privacy

No remote model API is used. In browser-local mode, face detection and pinhole geometry run in the user's browser from static MediaPipe assets served by the frontend. In paired-backend mode, inference runs in the local FastAPI process and camera storage is capacity one. When **This device** capture uploads to the paired backend, compressed frames travel over the configured HTTPS connection and may pass through the configured tunnel transport, but they are not used for cloud inference or stored by MonoRange AI. Benchmarking stores numeric samples and metadata by default. A still snapshot is exported only after an explicit user action.

## Known Limitations

- Monocular distance depends on assumed or measured face width and calibration quality.
- Face-box width varies with expression, hair, occlusion, detector behavior, lighting, and pose.
- Pose correction is an approximation and is intentionally disabled for unreliable or extreme yaw.
- Built-in generic mode assumes a 60-degree horizontal field of view and 0.145 m face width; it is a low-quality starting estimate, not measured calibration.
- Browser-local Vercel mode uses generic camera assumptions until a backend-backed calibration profile is available; do not present its values as benchmarked accuracy.
- Camera focal behavior can change with autofocus, digital zoom, crop, and resolution mode.
- The default principal point is an approximation unless independently calibrated.
- No controlled hardware benchmark values have been collected in this repository.
- Browser-camera permission, mobile thermal behavior, tunnel reliability, and long-duration physical performance require manual verification on judging hardware.

See [docs/LIMITATIONS.md](docs/LIMITATIONS.md) and [docs/ROBUSTNESS_TESTS.md](docs/ROBUSTNESS_TESTS.md).

## Screenshot Placeholders

Replace these placeholders only with captures from a functioning local run. Do not insert simulated measurements into submission screenshots.

| View | Placeholder |
|---|---|
| Live estimation | `[Capture: annotated feed, estimated distance, approximate angle, quality, likely range]` |
| Personalised calibration | `[Capture: accepted/rejected progress and saved profile result]` |
| Benchmark summary | `[Capture after real run: actual error, detection, FPS, and latency results]` |
| Adaptive telemetry | `[Capture: scheduler intervals, decision, reason, CPU, and memory]` |

## Three-Minute Demonstration Flow

1. **0:00-0:25** Explain the problem and local, single-camera approach.
2. **0:25-0:45** Start the camera and identify generic/no-profile mode.
3. **0:45-1:10** Activate or demonstrate personalised calibration.
4. **1:10-1:40** Move closer/farther and left/right; point out signs and units.
5. **1:40-2:00** Turn the head to show pose guidance and correction state.
6. **2:00-2:20** Toggle raw/filtered values and show bounded smoothing.
7. **2:20-2:45** Run a short real benchmark and show actual results only.
8. **2:45-3:00** Explain local privacy and limitations honestly.

The exact narration and hardware-failure fallback are in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Verification Commands

```powershell
cd backend
py -3.11 -m ruff format --check .
py -3.11 -m ruff check .
py -3.11 -m pytest

cd ..\frontend
npm run lint
npm run build
```

Hardware-dependent verification is deliberately separated from automated results in [docs/ROBUSTNESS_TESTS.md](docs/ROBUSTNESS_TESTS.md).
