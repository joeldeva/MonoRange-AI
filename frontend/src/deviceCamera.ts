import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react';
import {
  CameraStatusResponse,
  startBrowserCamera,
  stopBrowserCamera,
  uploadBrowserCameraFrame,
} from './api';
import {
  createInitialLocalVisionMetrics,
  LocalVisionEstimator,
  type LocalVisionMetrics,
} from './localVision';

export type DeviceCameraState =
  | 'idle'
  | 'requesting'
  | 'streaming'
  | 'stopping'
  | 'stopped'
  | 'error';

export type CameraFacingMode = 'user' | 'environment';
export type CameraInput = `device:${CameraFacingMode}` | `backend:${number}`;

export function deviceFacingMode(input: CameraInput): CameraFacingMode | null {
  if (input === 'device:user') return 'user';
  if (input === 'device:environment') return 'environment';
  return null;
}

export function backendCameraIndex(input: CameraInput): number | null {
  if (!input.startsWith('backend:')) return null;
  const index = Number(input.slice('backend:'.length));
  return Number.isInteger(index) ? index : null;
}

export interface DeviceCameraOptions {
  facingMode: CameraFacingMode;
  width: number;
  height: number;
  fps: number;
}

const MAX_UPLOAD_FPS = 10;
const MAX_LOCAL_DETECTION_FPS = 10;
const JPEG_QUALITY = 0.72;

export function useDeviceCamera() {
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [state, setState] = useState<DeviceCameraState>('idle');
  const [error, setError] = useState<string | null>(null);
  const [backendUploadWarning, setBackendUploadWarning] = useState<string | null>(null);
  const [localMetrics, setLocalMetrics] = useState<LocalVisionMetrics | null>(null);
  const [lastFrameAt, setLastFrameAt] = useState<number | null>(null);
  const generationRef = useRef(0);
  const streamRef = useRef<MediaStream | null>(null);
  const captureVideoRef = useRef<HTMLVideoElement | null>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const uploadTimerRef = useRef<number | null>(null);
  const uploadAbortRef = useRef<AbortController | null>(null);
  const localVisionFrameRef = useRef<number | null>(null);
  const localVisionEstimatorRef = useRef<LocalVisionEstimator | null>(null);
  const backendUploadEnabledRef = useRef(false);

  const supported = Boolean(
    window.isSecureContext && navigator.mediaDevices?.getUserMedia,
  );

  const releaseLocalCamera = useCallback(() => {
    generationRef.current += 1;
    if (uploadTimerRef.current !== null) {
      window.clearTimeout(uploadTimerRef.current);
      uploadTimerRef.current = null;
    }
    if (localVisionFrameRef.current !== null) {
      window.cancelAnimationFrame(localVisionFrameRef.current);
      localVisionFrameRef.current = null;
    }
    uploadAbortRef.current?.abort();
    uploadAbortRef.current = null;
    backendUploadEnabledRef.current = false;
    localVisionEstimatorRef.current?.reset();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (captureVideoRef.current) {
      captureVideoRef.current.pause();
      captureVideoRef.current.srcObject = null;
      captureVideoRef.current.remove();
      captureVideoRef.current = null;
    }
    captureCanvasRef.current = null;
    setStream(null);
    setLocalMetrics(null);
    return generationRef.current;
  }, []);

  const stop = useCallback(async () => {
    setState('stopping');
    releaseLocalCamera();
    setLastFrameAt(null);
    setBackendUploadWarning(null);
    try {
      const status = await stopBrowserCamera();
      setState('stopped');
      setError(null);
      return status;
    } catch (cause) {
      setState('stopped');
      setError(null);
      setBackendUploadWarning(`Backend camera stop was unavailable. ${readableCameraError(cause)}`);
      return buildLocalCameraStatus('stopped', null, 0, 0, 0);
    }
  }, [releaseLocalCamera]);

  const start = useCallback(
    async (options: DeviceCameraOptions): Promise<CameraStatusResponse | null> => {
      const generation = releaseLocalCamera();
      setState('requesting');
      setError(null);
      setBackendUploadWarning(null);
      setLastFrameAt(null);

      if (!window.isSecureContext) {
        setState('error');
        setError('Camera access requires a secure HTTPS connection.');
        return null;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        setState('error');
        setError('This browser does not provide camera access. Use a current mobile browser.');
        return null;
      }

      let mediaStream: MediaStream | null = null;
      try {
        mediaStream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {
            facingMode: { ideal: options.facingMode },
            width: { ideal: options.width },
            height: { ideal: options.height },
            frameRate: { ideal: options.fps, max: options.fps },
          },
        });
        if (generation !== generationRef.current) {
          mediaStream.getTracks().forEach((track) => track.stop());
          return null;
        }

        const video = document.createElement('video');
        video.muted = true;
        video.autoplay = true;
        video.playsInline = true;
        video.setAttribute('aria-hidden', 'true');
        video.style.cssText =
          'position:fixed;width:1px;height:1px;left:-10px;bottom:0;opacity:0;pointer-events:none';
        video.srcObject = mediaStream;
        document.body.appendChild(video);
        await video.play();

        const outputSize = fitProcessingSize(
          video.videoWidth || options.width,
          video.videoHeight || options.height,
          options.width,
          options.height,
        );
        const canvas = document.createElement('canvas');
        canvas.width = outputSize.width;
        canvas.height = outputSize.height;

        let status = buildLocalCameraStatus(
          'running',
          -1,
          outputSize.width,
          outputSize.height,
          Math.min(MAX_UPLOAD_FPS, options.fps),
        );
        try {
          status = await startBrowserCamera({
            index: -1,
            width: outputSize.width,
            height: outputSize.height,
            fps: Math.min(MAX_UPLOAD_FPS, options.fps),
          });
          backendUploadEnabledRef.current = true;
          setBackendUploadWarning(null);
        } catch (cause) {
          backendUploadEnabledRef.current = false;
          setBackendUploadWarning(`Backend offline. Running browser-local estimation. ${readableCameraError(cause)}`);
        }
        if (generation !== generationRef.current) {
          mediaStream.getTracks().forEach((track) => track.stop());
          video.remove();
          return null;
        }

        streamRef.current = mediaStream;
        captureVideoRef.current = video;
        captureCanvasRef.current = canvas;
        setStream(mediaStream);
        setState('streaming');
        setLocalMetrics({
          ...createInitialLocalVisionMetrics(),
          status: 'loading_model',
          frameWidth: outputSize.width,
          frameHeight: outputSize.height,
          rejectionReason: 'model_loading',
        });

        const track = mediaStream.getVideoTracks()[0];
        track?.addEventListener(
          'ended',
          () => {
            if (generation !== generationRef.current) return;
            releaseLocalCamera();
            setState('error');
            setError('Camera capture ended. Reconnect the camera and press Start again.');
            void stopBrowserCamera();
          },
          { once: true },
        );

        const intervalMs = 1000 / Math.min(MAX_UPLOAD_FPS, Math.max(1, options.fps));
        const uploadLatestFrame = async () => {
          if (generation !== generationRef.current || !backendUploadEnabledRef.current) return;
          const currentVideo = captureVideoRef.current;
          const currentCanvas = captureCanvasRef.current;
          const context = currentCanvas?.getContext('2d', { alpha: false });
          if (!currentVideo || !currentCanvas || !context || currentVideo.readyState < 2) {
            uploadTimerRef.current = window.setTimeout(uploadLatestFrame, intervalMs);
            return;
          }

          // The canvas reads the unmirrored media frame. Preview mirroring is CSS-only.
          context.drawImage(currentVideo, 0, 0, currentCanvas.width, currentCanvas.height);
          const frame = await canvasToJpeg(currentCanvas);
          if (generation !== generationRef.current) return;
          if (!frame) {
            setError('The browser could not encode a camera frame.');
            uploadTimerRef.current = window.setTimeout(uploadLatestFrame, 1000);
            return;
          }

          const abortController = new AbortController();
          uploadAbortRef.current = abortController;
          try {
            await uploadBrowserCameraFrame(frame, abortController.signal);
            if (generation !== generationRef.current) return;
            setLastFrameAt(Date.now());
            setBackendUploadWarning(null);
          } catch (cause) {
            if (generation !== generationRef.current || abortController.signal.aborted) return;
            backendUploadEnabledRef.current = false;
            setBackendUploadWarning(`Backend upload paused. Browser-local estimation is still active. ${readableCameraError(cause)}`);
          } finally {
            if (uploadAbortRef.current === abortController) uploadAbortRef.current = null;
          }
          if (generation === generationRef.current) {
            uploadTimerRef.current = window.setTimeout(uploadLatestFrame, intervalMs);
          }
        };
        void startLocalVisionLoop({
          generation,
          fps: Math.min(MAX_LOCAL_DETECTION_FPS, options.fps),
          video,
          onMetrics: setLocalMetrics,
          onModelError: (message) =>
            setLocalMetrics({
              ...createInitialLocalVisionMetrics(),
              status: 'model_error',
              frameWidth: outputSize.width,
              frameHeight: outputSize.height,
              warnings: ['browser_local_model_error'],
              rejectionReason: message,
            }),
          generationRef,
          frameRef: localVisionFrameRef,
          estimatorRef: localVisionEstimatorRef,
        });
        if (backendUploadEnabledRef.current) void uploadLatestFrame();
        return status;
      } catch (cause) {
        mediaStream?.getTracks().forEach((track) => track.stop());
        if (generation === generationRef.current) {
          releaseLocalCamera();
          setState('error');
          setError(readableCameraError(cause));
        }
        return null;
      }
    },
    [releaseLocalCamera],
  );

  useEffect(
    () => () => {
      releaseLocalCamera();
      void stopBrowserCamera();
    },
    [releaseLocalCamera],
  );

  return {
    stream,
    state,
    error,
    backendUploadWarning,
    localMetrics,
    lastFrameAt,
    supported,
    start,
    stop,
  };
}

async function startLocalVisionLoop({
  generation,
  fps,
  video,
  onMetrics,
  onModelError,
  generationRef,
  frameRef,
  estimatorRef,
}: {
  generation: number;
  fps: number;
  video: HTMLVideoElement;
  onMetrics: (metrics: LocalVisionMetrics) => void;
  onModelError: (message: string) => void;
  generationRef: MutableRefObject<number>;
  frameRef: MutableRefObject<number | null>;
  estimatorRef: MutableRefObject<LocalVisionEstimator | null>;
}): Promise<void> {
  const estimator = estimatorRef.current ?? new LocalVisionEstimator();
  estimatorRef.current = estimator;
  try {
    await estimator.initialize();
  } catch (cause) {
    if (generation === generationRef.current) onModelError(readableCameraError(cause));
    return;
  }
  if (generation !== generationRef.current) return;

  const intervalMs = 1000 / Math.min(MAX_LOCAL_DETECTION_FPS, Math.max(1, fps));
  let lastRun = 0;
  const run = (timestamp: number) => {
    if (generation !== generationRef.current) return;
    if (video.readyState >= 2 && timestamp - lastRun >= intervalMs) {
      lastRun = timestamp;
      try {
        onMetrics(estimator.detect(video, timestamp));
      } catch (cause) {
        onModelError(readableCameraError(cause));
      }
    }
    frameRef.current = window.requestAnimationFrame(run);
  };
  frameRef.current = window.requestAnimationFrame(run);
}

function buildLocalCameraStatus(
  state: string,
  index: number | null,
  width: number,
  height: number,
  fps: number,
): CameraStatusResponse {
  return {
    state,
    selected_index: index,
    requested_width: width || null,
    requested_height: height || null,
    requested_fps: fps || null,
    captured_frame_count: 0,
    camera_fps: 0,
    capture_failures: 0,
    latest_frame_timestamp: null,
    latest_frame_width: width || null,
    latest_frame_height: height || null,
    backend_name: 'browser-local',
    last_error: null,
    thread_alive: false,
    buffered_frame_count: 1,
    consecutive_failures: 0,
  };
}

function fitProcessingSize(
  sourceWidth: number,
  sourceHeight: number,
  maximumWidth: number,
  maximumHeight: number,
): { width: number; height: number } {
  const safeSourceWidth = Math.max(1, sourceWidth);
  const safeSourceHeight = Math.max(1, sourceHeight);
  const scale = Math.min(
    1,
    maximumWidth / safeSourceWidth,
    maximumHeight / safeSourceHeight,
  );
  return {
    width: Math.max(1, Math.round(safeSourceWidth * scale)),
    height: Math.max(1, Math.round(safeSourceHeight * scale)),
  };
}

function canvasToJpeg(canvas: HTMLCanvasElement): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', JPEG_QUALITY));
}

function readableCameraError(cause: unknown): string {
  if (cause instanceof DOMException) {
    if (cause.name === 'NotAllowedError' || cause.name === 'SecurityError') {
      return 'Camera permission was denied. Allow camera access in site settings, then retry.';
    }
    if (cause.name === 'NotFoundError' || cause.name === 'OverconstrainedError') {
      return 'No suitable camera was found on this device.';
    }
    if (cause.name === 'NotReadableError' || cause.name === 'AbortError') {
      return 'The camera is unavailable or already being used by another app.';
    }
  }
  return cause instanceof Error ? cause.message : 'Camera access failed.';
}
