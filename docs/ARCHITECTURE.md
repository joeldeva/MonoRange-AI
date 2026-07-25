# Architecture

## Design Goals

MonoRange AI is a local, testable monocular ranging pipeline. Its main constraints are low latency, bounded memory, graceful degradation, typed delivery, and separation between acquisition, inference, geometry, filtering, and presentation.

## Runtime Topology

```mermaid
flowchart TB
    subgraph Capture
        VC[OpenCV VideoCapture]
        CT[Camera thread]
        BC[Browser getUserMedia]
        BI[Bounded browser-frame ingress]
        LF[Latest FrameSnapshot]
        VC --> CT -->|replace, never append| LF
        BC -->|one in-flight upload| BI -->|replace, never append| LF
    end

    subgraph Vision
        DS[FaceProcessingService thread]
        FD[MediaPipeFaceDetector]
        TS[Face selection and IoU continuity]
        PS[FacePoseService thread]
        FL[Optional Face Landmarker]
        PNP[OpenCV solvePnP]
        LF --> DS --> FD --> TS
        LF --> PS --> FL --> PNP
    end

    subgraph Measurement
        CP[Calibration profile]
        GE[Pure geometry]
        MS[Measurement validation and filtering]
        TS --> GE
        PNP --> GE
        CP --> GE --> MS
    end

    subgraph Delivery
        SNAP[Aggregated MetricsSnapshot]
        ANN[Annotation renderer]
        WS[WebSocket]
        API[REST]
        MJPEG[MJPEG and JPEG snapshot]
        MS --> SNAP --> WS
        SNAP --> API
        LF --> ANN
        MS --> ANN --> MJPEG
    end

    subgraph Client
        REACT[React and TypeScript]
        WFD[Browser MediaPipe FaceDetector]
        WGE[Browser-local pinhole geometry]
        WS --> REACT
        API --> REACT
        MJPEG --> REACT
        REACT --> BC
        BC --> WFD --> WGE --> REACT
    end

    subgraph Evaluation
        BS[BenchmarkService thread]
        JSON[Atomic JSON session]
        CSV[CSV export]
        MS --> BS --> JSON
        BS --> CSV
    end
```

## Module Ownership

| Module | Responsibility |
|---|---|
| `camera.py` | OpenCV and browser-frame source lifecycle, reconnect/stale handling, FPS counters, capacity-one frame snapshot. |
| `detection.py` | Replaceable detector contract, MediaPipe Tasks adapter, box sanitation, selection modes, track continuity, detector metrics. |
| `processing.py` | Independent face-detection worker consuming only unseen latest frames. |
| `pose.py` | Optional lower-frequency landmark inference, `solvePnP`, confidence, and pose lifecycle. |
| `geometry.py` | Pure validated face centre, distance, angle, lateral offset, calibration, resolution scaling, yaw-width calculations. |
| `measurement.py` | State machine, filters, rate limits, quality, estimated uncertainty, and stale-value expiry. |
| `calibration.py` | Session validation, MAD rejection, profile quality, atomic JSON profiles, resolution-aware activation. |
| `adaptive.py` | Fixed modes and deterministic adaptive policy with bounds, hysteresis, and minimum change interval. |
| `annotation.py` | Display-only OpenCV annotation and JPEG encoding. |
| `delivery.py` | Render FPS and dropped-render accounting. |
| `benchmark.py` | Single active benchmark, bounded samples, metric calculation, JSON persistence, CSV export. |
| `frame_quality.py` | Luminance, contrast, and backlighting warnings. |
| `schemas.py` | Pydantic HTTP and WebSocket contracts. |
| `runtime.py` | Thread-safe mutable runtime settings. |
| `main.py` | Composition root, lifespan, endpoints, and snapshot assembly. Domain algorithms do not live here. |

## Concurrency and Backpressure

- Camera capture owns `VideoCapture` on one background thread.
- `CameraManager.latest_frame()` returns a copied `FrameSnapshot`; consumers cannot mutate shared storage.
- There is no frame queue. A new capture replaces the previous frame.
- Detection and pose run on separate threads and skip already-seen sequence numbers.
- Detector and landmark intervals reduce work by skipping frames, not delaying newer frames.
- WebSocket clients independently receive aggregated snapshots. They do not start new capture or inference workers.
- MJPEG is generated per connected client from the current frame. A slow client does not enqueue frames in the vision pipeline.
- Benchmark recording uses one worker and rejects overlapping runs.

## Bounded State

| State | Bound |
|---|---|
| Camera frames | Exactly one latest frame. |
| Detector FPS timestamps | Fixed `deque` window. |
| Median, MAD, and jitter history | Fixed `deque` windows from settings. |
| Calibration samples | `max(required * 2, required + 60)`. |
| Benchmark samples | 36,000 maximum; oldest samples are discarded and counted. |
| Live distance chart | 38 points, approximately 15 seconds at 400 ms sampling. |
| Benchmark screen stream/table | Last 300 samples. |
| Benchmark charts | Last 120 samples; comparison bars use last 24. |
| Frontend log | 500 entries. |
| Browser-local estimation | One active video frame at a time; no frame queue; 37-value smoothing history. |

## Startup and Shutdown

FastAPI lifespan startup attempts to load the local detector and optional landmark models, loads calibration storage, starts detection and pose workers, applies Balanced mode, and starts the adaptive evaluation task. Missing models create warnings rather than terminating the API.

Shutdown cancels the scheduler task, stops pose and detection workers, stops the camera, joins worker threads with bounded waits, closes MediaPipe tasks, and releases OpenCV `VideoCapture`.

## Storage

- Calibration profiles: `backend/data/calibration_profiles.json`.
- Benchmark sessions: `backend/data/benchmarks/<session-id>.json`.
- Benchmark CSV and JSON exports are generated from the current bounded session.
- Calibration and benchmark JSON writes use temporary files plus `os.replace`.
- Corrupt calibration JSON is quarantined with a `.corrupt` suffix.
- Model and runtime data directories are ignored by Git except `.gitkeep`.

## Trust Boundaries

- No cloud inference or remote model call exists in the runtime.
- CORS defaults to the local Vite origin and permits the deployed Vercel frontend pattern.
- Environment files contain configuration, not credentials.
- The browser receives annotated frames and structured metrics over HTTP/WebSocket when the backend is reachable.
- In device-camera mode, the frontend can run a browser-local MediaPipe Face Detector and pinhole geometry path so Vercel remains usable when the local backend or tunnel is offline.
- When paired-backend upload is active, the browser sends one JPEG frame at a time to the local backend; no client upload queue is used.
- Snapshot export requires explicit user action.

## Failure Isolation

Camera, detector, pose, storage, MJPEG, WebSocket, and benchmark failures are translated into structured states, warnings, or HTTP errors. Missing detection is a normal result. All measurement fields are optional when invalid, and JSON serialization rejects non-finite numbers.
