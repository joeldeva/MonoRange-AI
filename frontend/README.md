# MonoRange AI Frontend

React + TypeScript + Vite frontend generated through Stitch and integrated with the MonoRange AI backend.

## Local Development

```bash
npm install
npm run dev -- --host 127.0.0.1 --port 3000
```

Environment variables:

- `VITE_REST_API_BASE_URL`
- `VITE_WS_URL`
- `VITE_MJPEG_STREAM_URL`

The live screen can use the current browser device camera with browser-local MediaPipe estimation, or a camera attached to the FastAPI host. When the backend is reachable, browser-camera capture can also upload one compressed frame at a time to the backend. Browser-camera capture requires HTTPS outside `localhost`.
