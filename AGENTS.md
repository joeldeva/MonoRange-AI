# MonoRange AI Agent Conventions

## Current Stage
- The local end-to-end camera, detection, geometry, calibration, pose, stability, delivery, benchmark, and adaptive-mode architecture is implemented.
- Keep the Stitch-generated frontend in `frontend/` and preserve its visual design.
- Do not fabricate camera measurements, benchmark values, model availability, or hardware test results.
- Keep benchmark result tables and screenshots empty until they come from a documented physical run.

## Project Layout
- `frontend/`: React + TypeScript + Vite Stitch-generated UI.
- `backend/`: Python FastAPI service.
- `backend/app/`: application code.
- `backend/tests/`: backend tests.
- `backend/models/`: future local model assets. Do not commit large model files.
- `backend/data/`: future local runtime data. Do not commit generated data.

## Backend Rules
- Use Python 3.11-compatible code.
- Keep configuration in `backend/app/settings.py` with `pydantic-settings`.
- Keep API response models typed with Pydantic.
- Keep startup/shutdown behavior in FastAPI lifespan handlers.
- Keep camera capture, detection, pose, geometry, filtering, annotation, calibration, benchmarking, and adaptive scheduling in separate modules.
- Process only the latest camera frame. Detector and pose frame intervals must skip work without queueing frames.
- Fixed processing modes must bypass the adaptive scheduler immediately.
- Camera and detector failures must expire stale measurements instead of republishing old geometry.
- New failure handling must expose a stable state or warning code and be recorded in `docs/ROBUSTNESS_TESTS.md`.
- Keep capture, calibration, benchmark, WebSocket, MJPEG, chart, and log retention explicitly bounded.
- Automated tests must use temporary storage or suppress persistence; do not leave generated sessions in `backend/data/`.
- Use structured JSON application logging.
- Add tests for every endpoint introduced.
- Run `ruff format`, `ruff check`, and `pytest` before handoff.

## Frontend Rules
- Keep the existing design language, components, and navigation.
- Add integration through a typed API client instead of scattering `fetch` calls.
- Read API URLs from Vite env vars.
- Treat mirroring as CSS/display-only; backend geometry always uses the unmirrored frame.
- Keep rolling chart and telemetry buffers bounded.
- Run `npm run lint` and `npm run build` before handoff.

## Documentation Rules
- Keep `README.md` and `docs/` aligned with implemented endpoints, formulas, defaults, and lifecycle behavior.
- Clearly separate automated verification from physical-camera observations.
- Do not convert unavailable measurements into zero for display, storage, or documentation.

## Secrets
- Do not commit real API keys, tokens, camera credentials, or private endpoints.
- `.env.example` may contain only non-secret local development defaults.
