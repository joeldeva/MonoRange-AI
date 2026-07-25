/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useEffect, useRef, useState } from 'react';
import { CircleCheck, CircleOff, LoaderCircle } from 'lucide-react';
import { EstimationSettings } from '../types';
import { BackendMetrics, MJPEG_STREAM_URL } from '../api';
import { DeviceCameraState } from '../deviceCamera';

interface CameraViewportProps {
  settings: EstimationSettings;
  isLive: boolean;
  isCalibrating?: boolean;
  backendMetrics?: BackendMetrics;
  mirroredPreview?: boolean;
  backendConnected?: boolean;
  socketState?: 'connecting' | 'open' | 'closed';
  deviceStream?: MediaStream | null;
  deviceCameraState?: DeviceCameraState;
  deviceCameraError?: string | null;
}

export const CameraViewport: React.FC<CameraViewportProps> = ({
  settings,
  isLive,
  isCalibrating = false,
  backendMetrics,
  mirroredPreview = false,
  backendConnected = true,
  socketState = 'closed',
  deviceStream = null,
  deviceCameraState = 'idle',
  deviceCameraError = null,
}) => {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [streamFailed, setStreamFailed] = useState(false);
  const [streamAttempt, setStreamAttempt] = useState(0);
  const [previewFailed, setPreviewFailed] = useState(false);
  const status = backendMetrics?.status ?? 'waiting_for_backend';
  const resolution = backendMetrics?.frame_width
    ? `${backendMetrics.frame_width}x${backendMetrics.frame_height}`
    : 'camera';
  const usingDeviceCamera = deviceStream !== null;

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.srcObject = deviceStream;
    setPreviewFailed(false);
    if (deviceStream) {
      void video.play().catch(() => setPreviewFailed(true));
    }
    return () => {
      video.srcObject = null;
    };
  }, [deviceStream]);

  useEffect(() => {
    setStreamFailed(false);
  }, [isLive, backendConnected]);

  useEffect(() => {
    if (!streamFailed || !isLive || !backendConnected || usingDeviceCamera) return;
    const timer = window.setTimeout(() => {
      setStreamAttempt((attempt) => attempt + 1);
      setStreamFailed(false);
    }, 2000);
    return () => window.clearTimeout(timer);
  }, [backendConnected, isLive, streamFailed, usingDeviceCamera]);

  const cameraReady = isLive && (usingDeviceCamera || backendConnected);
  const shouldShowStatusOverlay =
    isLive &&
    (Boolean(deviceCameraError) ||
      (!usingDeviceCamera && !backendConnected) ||
      status !== 'face_tracked');

  return (
    <div className="relative w-full aspect-[4/3] sm:aspect-video bg-[#050505] border border-white/10 rounded overflow-hidden group shadow-lg animate-fade-in">
      <div className="w-full h-full flex flex-col items-center justify-center bg-[#050505]">
        {usingDeviceCamera && !previewFailed ? (
          <video
            ref={videoRef}
            autoPlay
            muted
            playsInline
            aria-label="Live camera preview from this device"
            className={`h-full w-full object-contain bg-[#050505] ${mirroredPreview ? '-scale-x-100' : ''}`}
          />
        ) : isLive && backendConnected && !streamFailed ? (
          <img
            key={streamAttempt}
            src={`${MJPEG_STREAM_URL}?attempt=${streamAttempt}`}
            alt="Annotated MonoRange camera stream"
            className={`h-full w-full object-contain bg-[#050505] ${mirroredPreview ? '-scale-x-100' : ''}`}
            onLoad={() => setStreamFailed(false)}
            onError={() => setStreamFailed(true)}
          />
        ) : (
          <>
            {deviceCameraState === 'requesting' || (isLive && backendConnected) ? (
              <LoaderCircle className="mb-3 h-5 w-5 animate-spin text-[#C5A059]" />
            ) : (
              <CircleOff className="mb-3 h-5 w-5 text-white/35" />
            )}
            <div className="text-[#C5A059] text-xs font-mono tracking-[0.2em]">
              {deviceCameraState === 'requesting'
                ? 'WAITING FOR CAMERA PERMISSION'
                : streamFailed
                  ? 'STREAM RECONNECTING'
                  : 'CAMERA STANDBY'}
            </div>
            <div className="text-white/40 text-xs mt-2 text-center px-4">
              {deviceCameraError ??
                (streamFailed ? 'Waiting for the next camera frame' : 'Press Start to open this device camera')}
            </div>
          </>
        )}
      </div>

      {settings.showCrosshairs && (
        <div className="absolute inset-0 pointer-events-none">
          <div className="absolute left-1/2 top-0 bottom-0 border-l border-dashed border-[#C5A059]/20" />
          <div className="absolute top-1/2 left-0 right-0 border-t border-dashed border-[#C5A059]/20" />
          <div className="absolute left-1/2 top-1/2 w-20 h-20 -translate-x-1/2 -translate-y-1/2 rounded-full border border-[#C5A059]/15" />
          <div className="absolute left-1/2 top-1/2 w-1.5 h-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#C5A059]" />
        </div>
      )}

      {isCalibrating && (
        <div className="absolute left-1/2 top-1/2 w-48 h-64 -translate-x-1/2 -translate-y-1/2 rounded-[50%] border border-dashed border-[#C5A059] pointer-events-none" />
      )}

      <div className="absolute top-3 left-3 flex gap-2 z-20">
        <div className="flex items-center gap-1.5 bg-[#0A0A0A]/95 border border-white/10 px-2.5 py-1 rounded shadow-lg backdrop-blur">
          {cameraReady ? (
            <CircleCheck className="h-3 w-3 text-emerald-300" />
          ) : (
            <CircleOff className="h-3 w-3 text-white/45" />
          )}
          <span className="text-[9px] font-mono font-semibold tracking-wider text-white/90">
            {cameraReady ? (usingDeviceCamera ? 'DEVICE CAMERA' : 'BACKEND CAMERA') : 'STANDBY'}
          </span>
        </div>
      </div>

      {isLive && (
        <div className="absolute top-3 right-3 flex flex-col items-end gap-1 z-10">
          <div className="bg-[#0A0A0A]/90 border border-white/10 px-2 py-1 text-[9px] font-mono text-white/40 tracking-wider rounded backdrop-blur">
            {resolution} / {isCalibrating ? 'CALIBRATION' : backendMetrics?.mode ?? 'BALANCED'}
          </div>
        </div>
      )}

      {shouldShowStatusOverlay && (
        <div className="absolute bottom-3 right-3 left-3 bg-[#0A0A0A]/95 text-white/70 border border-white/10 px-3 py-2 rounded text-xs font-sans text-center backdrop-blur shadow z-20 animate-fade-in">
          {deviceCameraError ??
            (!usingDeviceCamera && !backendConnected
              ? `backend ${socketState === 'connecting' ? 'reconnecting' : 'offline'}`
              : status.replaceAll('_', ' '))}
        </div>
      )}
    </div>
  );
};
