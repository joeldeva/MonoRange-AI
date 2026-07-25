/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useEffect, useRef, useState } from 'react';
import { CameraViewport } from './CameraViewport';
import { EstimationSettings } from '../types';
import {
  AlertTriangle,
  Camera,
  Download,
  Lock,
  Maximize2,
  Minimize2,
  Play,
  RotateCcw,
  Square,
  ToggleLeft,
  ToggleRight,
} from 'lucide-react';
import { BackendMetrics, exportSnapshot, MeasurementStatusResponse } from '../api';
import { useCameraStatus, useLiveMetrics, useSettings } from '../hooks';
import { InlineState, MetricTooltip, StatusIndicator } from './UiStates';
import {
  backendCameraIndex,
  CameraInput,
  deviceFacingMode,
  useDeviceCamera,
} from '../deviceCamera';

interface LiveEstimationProps {
  settings: EstimationSettings;
  backendMetrics: BackendMetrics;
  measurementStatus: MeasurementStatusResponse | null;
  guidanceState: string;
  backendConnected: boolean;
  cameraHook: ReturnType<typeof useCameraStatus>;
  deviceCameraHook: ReturnType<typeof useDeviceCamera>;
  runtimeSettingsHook: ReturnType<typeof useSettings>;
  liveMetricsHook: ReturnType<typeof useLiveMetrics>;
  onLogAdd: (level: 'INFO' | 'WARN' | 'ERROR', message: string) => void;
  resetVersion: number;
  onResetSystem: () => void;
  isResetting: boolean;
}

export const LiveEstimation: React.FC<LiveEstimationProps> = ({
  settings,
  backendMetrics,
  measurementStatus,
  guidanceState,
  backendConnected,
  cameraHook,
  deviceCameraHook,
  runtimeSettingsHook,
  liveMetricsHook,
  onLogAdd,
  resetVersion,
  onResetSystem,
  isResetting,
}) => {
  const viewportRef = useRef<HTMLDivElement>(null);
  const [isLive, setIsLive] = useState<boolean>(deviceCameraHook.state === 'streaming');
  const [selectedCamera, setSelectedCamera] = useState<CameraInput>('device:user');
  const [resolution, setResolution] = useState<string>('640x480@30');
  const [rawOutput, setRawOutput] = useState<boolean>(false);
  const [mirroredPreview, setMirroredPreview] = useState<boolean>(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [snapshotState, setSnapshotState] = useState<'idle' | 'loading' | 'success' | 'error'>('idle');
  const [modeTransition, setModeTransition] = useState(false);
  const runtimeSettings = runtimeSettingsHook.settings;
  const yawCorrection = runtimeSettings?.yaw_correction_enabled ?? true;
  const selectedIsDeviceCamera = Boolean(deviceFacingMode(selectedCamera));
  const browserLocalActive = selectedIsDeviceCamera && deviceCameraHook.state === 'streaming';
  const canControlSelectedCamera = selectedIsDeviceCamera
    ? deviceCameraHook.supported
    : backendConnected;
  const liveProcessingAvailable = backendConnected || browserLocalActive;
  const isCameraBusy =
    cameraHook.state === 'loading' ||
    deviceCameraHook.state === 'requesting' ||
    deviceCameraHook.state === 'stopping';
  const isSettingsBusy = runtimeSettingsHook.state === 'loading';
  const selectedResolution = parseResolution(resolution);
  const metricsSnapshot = liveMetricsHook.snapshot;
  const activeProfile = metricsSnapshot?.active_calibration_profile?.profile ?? null;
  const usesGenericCalibration = browserLocalActive || !activeProfile || activeProfile.profile_type === 'generic';
  const activeWarnings = Array.from(
    new Set([
      ...(measurementStatus?.active_warnings ?? []),
      ...backendMetrics.warnings,
    ]),
  ).slice(0, 4);

  const liveMetrics = {
    distance: rawOutput
      ? (measurementStatus?.yaw_corrected_distance_m ?? null)
      : backendMetrics.measurement.distance_m,
    deviation: rawOutput ? (measurementStatus?.angle_deg ?? null) : backendMetrics.measurement.horizontal_angle_deg,
    lateralOffset: backendMetrics.measurement.lateral_offset_m,
    quality: Math.round(backendMetrics.confidence * 100),
    fps: backendMetrics.detector_fps,
    latency: backendMetrics.latency_ms,
    headYaw: backendMetrics.detection?.yaw_rad ? backendMetrics.detection.yaw_rad * (180 / Math.PI) : null,
  };

  // sliding telemetry history buffer for the graph
  const [history, setHistory] = useState<{ raw: number[]; filtered: number[] }>({
    raw: [],
    filtered: [],
  });

  useEffect(() => {
    if (deviceFacingMode(selectedCamera)) {
      setIsLive(
        deviceCameraHook.state === 'requesting' || deviceCameraHook.state === 'streaming',
      );
    } else {
      setIsLive(backendMetrics.camera_connected);
    }
  }, [backendMetrics.camera_connected, deviceCameraHook.state, selectedCamera]);

  useEffect(() => {
    setSelectedCamera('device:user');
    setResolution('640x480@30');
    setRawOutput(false);
    setMirroredPreview(false);
    setHistory({ raw: [], filtered: [] });
    setSnapshotState('idle');
  }, [resetVersion]);

  useEffect(() => {
    const onFullscreenChange = () =>
      setIsFullscreen(document.fullscreenElement === viewportRef.current);
    document.addEventListener('fullscreenchange', onFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange);
  }, []);

  // Update telemetry history when isLive is active
  useEffect(() => {
    if (!isLive) return;

    const interval = setInterval(() => {
      const distance = liveMetrics.distance;
      if (distance === null) return;
      const rawDistance = measurementStatus?.raw_distance_m ?? distance;
      setHistory((prev) => ({
        raw: [...prev.raw.slice(-37), rawDistance],
        filtered: [...prev.filtered.slice(-37), distance],
      }));
    }, 400);

    return () => clearInterval(interval);
  }, [isLive, liveMetrics.distance, measurementStatus?.raw_distance_m]);

  const handleStart = async () => {
    const facingMode = deviceFacingMode(selectedCamera);
    if (facingMode) {
      const status = await deviceCameraHook.start({
        facingMode,
        width: selectedResolution.width,
        height: selectedResolution.height,
        fps: selectedResolution.fps,
      });
      setIsLive(Boolean(status));
      onLogAdd(
        status ? 'INFO' : 'ERROR',
        status
          ? `This device ${facingMode === 'user' ? 'front' : 'rear'} camera started.`
          : 'Device camera start failed.',
      );
      return;
    }

    const index = backendCameraIndex(selectedCamera) ?? 0;
    const status = await cameraHook.runCameraCommand('start', {
      index,
      width: selectedResolution.width,
      height: selectedResolution.height,
      fps: selectedResolution.fps,
    });
    setIsLive(Boolean(status));
    onLogAdd(
      status ? 'INFO' : 'ERROR',
      status ? `Backend camera ${index} started.` : 'Backend camera start failed.',
    );
  };

  const handleStop = async () => {
    setIsLive(false);
    const status = deviceFacingMode(selectedCamera)
      ? await deviceCameraHook.stop()
      : await cameraHook.runCameraCommand('stop');
    onLogAdd(status ? 'INFO' : 'ERROR', status ? 'Camera stopped.' : 'Camera stop failed.');
  };

  const handleCaptureSnapshot = async () => {
    if (!isLive || !metricsSnapshot || snapshotState === 'loading') return;
    setSnapshotState('loading');
    try {
      await exportSnapshot(metricsSnapshot);
      setSnapshotState('success');
      onLogAdd('INFO', 'Annotated snapshot and timestamped metrics exported.');
    } catch (error) {
      setSnapshotState('error');
      onLogAdd('ERROR', error instanceof Error ? error.message : 'Snapshot export failed.');
    }
  };

  const updateBackendMode = async (modeLabel: 'Fast' | 'Balanced' | 'Accurate' | 'Adaptive') => {
    const mode = modeLabel.includes('Fast')
      ? 'Fast'
      : modeLabel.includes('Accurate')
        ? 'Accurate'
        : modeLabel.includes('Adaptive')
          ? 'Adaptive'
          : 'Balanced';
    setModeTransition(true);
    const patched = await runtimeSettingsHook.patch({ active_mode: mode });
    window.setTimeout(() => setModeTransition(false), 250);
    onLogAdd(
      patched ? 'INFO' : 'ERROR',
      patched ? `Backend mode changed: ${mode}` : 'Backend mode update failed.',
    );
  };

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await viewportRef.current?.requestFullscreen();
      }
    } catch {
      onLogAdd('WARN', 'Full-screen mode is unavailable in this browser.');
    }
  };

  const handleRestart = async () => {
    const facingMode = deviceFacingMode(selectedCamera);
    const status = facingMode
      ? await deviceCameraHook.start({
          facingMode,
          width: selectedResolution.width,
          height: selectedResolution.height,
          fps: selectedResolution.fps,
        })
      : await cameraHook.runCameraCommand('restart', {
          index: backendCameraIndex(selectedCamera) ?? 0,
          width: selectedResolution.width,
          height: selectedResolution.height,
          fps: selectedResolution.fps,
        });
    setIsLive(Boolean(status));
    onLogAdd(status ? 'INFO' : 'ERROR', status ? 'Camera restarted.' : 'Camera restart failed.');
  };

  const toggleYawCorrection = () => {
    void runtimeSettingsHook.patch({ yaw_correction_enabled: !yawCorrection }).then((patched) => {
      onLogAdd(
        patched ? 'INFO' : 'ERROR',
        patched
          ? `Yaw correction ${patched.yaw_correction_enabled ? 'enabled' : 'disabled'}.`
          : 'Yaw correction update failed.',
      );
    });
  };

  return (
    <div
      ref={viewportRef}
      className={`space-y-6 animate-fade-in transition-opacity duration-300 ${modeTransition ? 'opacity-70' : 'opacity-100'} ${isFullscreen ? 'overflow-y-auto bg-[#050505] p-4 sm:p-6' : ''}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <StatusIndicator
            tone={isCameraBusy ? 'working' : backendMetrics.camera_connected ? 'ready' : canControlSelectedCamera ? 'warning' : 'offline'}
            label={
              isCameraBusy
                ? 'Camera changing'
                : browserLocalActive
                  ? 'Browser local ready'
                  : backendMetrics.camera_connected
                    ? 'Live system ready'
                    : canControlSelectedCamera
                      ? 'Camera stopped'
                      : 'Backend disconnected'
            }
          />
          <span className="font-mono text-[9px] uppercase tracking-wider text-white/40">
            {rawOutput ? 'Showing raw estimates' : 'Showing filtered estimates'}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onResetSystem}
            disabled={isResetting}
            className="flex items-center gap-1.5 rounded border border-white/10 px-2.5 py-1.5 font-mono text-[9px] uppercase tracking-wider text-white/60 transition-colors hover:text-[#C5A059] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059] disabled:opacity-40 sm:hidden"
          >
            <RotateCcw className={`h-3.5 w-3.5 ${isResetting ? 'animate-spin' : ''}`} /> Reset system
          </button>
          <button
            type="button"
            onClick={() => void toggleFullscreen()}
            className="flex items-center gap-1.5 rounded border border-white/10 px-2.5 py-1.5 font-mono text-[9px] uppercase tracking-wider text-white/60 transition-colors hover:border-[#C5A059]/40 hover:text-[#C5A059] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059]"
            aria-label={isFullscreen ? 'Exit full-screen view' : 'Enter full-screen view'}
          >
            {isFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            <span className="hidden sm:inline">{isFullscreen ? 'Exit full screen' : 'Full screen'}</span>
          </button>
        </div>
      </div>

      {usesGenericCalibration ? (
        <div className="flex items-start gap-2 rounded border border-amber-300/30 bg-amber-300/5 px-3 py-2 text-amber-100" role="status">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="text-xs font-medium">{browserLocalActive ? 'Browser generic estimate active' : activeProfile ? 'Generic calibration active' : 'No active calibration profile'}</p>
            <p className="mt-0.5 text-[10px] text-amber-100/65">Calibration recommended for this camera and resolution.</p>
          </div>
        </div>
      ) : null}
      {/* Top Banner and Main layout container */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        
        {/* Left Column: Viewport & HUD Indicators (Span 8) */}
        <div className="col-span-12 lg:col-span-8 flex flex-col gap-4">
          <CameraViewport
            settings={settings}
            isLive={isLive}
            backendMetrics={backendMetrics}
            mirroredPreview={mirroredPreview}
            backendConnected={backendConnected}
            socketState={liveMetricsHook.socketState}
            deviceStream={deviceCameraHook.stream}
            deviceCameraState={deviceCameraHook.state}
            deviceCameraError={deviceCameraHook.error}
          />
        </div>

        {/* Right Column: Controls & Quality Analysis (Span 4) */}
        <div className="col-span-12 lg:col-span-4 flex flex-col gap-6">
          
          {/* Controls Panel */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col gap-4 shadow-md relative overflow-hidden">
            <h3 className="text-xs font-serif italic text-[#C5A059] border-b border-white/10 pb-2 uppercase tracking-[0.2em] font-normal">
              Camera Controls
            </h3>
            
            {/* Quick buttons */}
            <div className="grid grid-cols-2 gap-2.5">
              <button
                onClick={() => void handleStart()}
                disabled={isCameraBusy || !canControlSelectedCamera}
                aria-label="Start selected camera"
                className={`flex items-center justify-center gap-1.5 font-mono text-xs py-2 px-3 rounded transition-all duration-300 ${
                  isCameraBusy || !canControlSelectedCamera
                    ? 'bg-[#C5A059]/10 text-[#C5A059]/60 border border-[#C5A059]/20 cursor-not-allowed'
                    : 'bg-[#C5A059] text-[#050505] hover:bg-[#D5B069] font-bold shadow-[0_2px_10px_rgba(197,160,89,0.2)]'
                }`}
              >
                <Play className="w-3.5 h-3.5 fill-current" />
                <span>Start</span>
              </button>

              <button
                onClick={() => void handleStop()}
                disabled={isCameraBusy || !isLive}
                aria-label="Stop camera"
                className={`flex items-center justify-center gap-1.5 font-mono text-xs py-2 px-3 rounded border border-white/10 transition-colors duration-300 ${
                  !isLive || isCameraBusy
                    ? 'bg-white/5 text-white/30 cursor-not-allowed'
                    : 'bg-transparent text-white/90 hover:bg-white/5 hover:text-[#C5A059]'
                }`}
              >
                <Square className="w-3.5 h-3.5 fill-current" />
                <span>Stop</span>
              </button>

              <button
                onClick={() => void handleCaptureSnapshot()}
                disabled={!isLive || !metricsSnapshot || snapshotState === 'loading'}
                aria-label="Export annotated snapshot and metrics"
                className={`col-span-2 flex items-center justify-center gap-1.5 font-mono text-xs py-2.5 px-3 rounded border border-white/10 transition-all duration-300 ${
                  !isLive || !metricsSnapshot
                    ? 'opacity-30 cursor-not-allowed'
                    : 'bg-transparent text-white/90 hover:bg-white/5 hover:border-[#C5A059]/40 hover:text-[#C5A059]'
                }`}
              >
                {snapshotState === 'loading' ? <Download className="w-3.5 h-3.5 animate-pulse" /> : <Camera className="w-3.5 h-3.5" />}
                <span>{snapshotState === 'loading' ? 'Exporting...' : snapshotState === 'success' ? 'Snapshot Exported' : 'Export Snapshot'}</span>
              </button>
            </div>

            {/* Selector Fields */}
            <div className="flex flex-col gap-3.5 mt-1">
              <div className="flex flex-col gap-1.5">
                <label className="text-[9px] font-mono tracking-widest text-white/40 uppercase">
                  Select Camera Input
                </label>
                <select
                  value={selectedCamera}
                  onChange={(e) => {
                    setSelectedCamera(e.target.value as CameraInput);
                    onLogAdd('INFO', `Switched input device: ${e.target.value}`);
                  }}
                  className="bg-[#050505] border border-white/10 text-xs font-mono text-white/90 rounded px-3 py-2.5 focus:border-[#C5A059] outline-none transition-colors"
                >
                  <option value="device:user">This device - front camera</option>
                  <option value="device:environment">This device - rear camera</option>
                  {cameraHook.cameras
                    .filter((camera) => camera.index >= 0)
                    .map((camera) => (
                      <option key={camera.index} value={`backend:${camera.index}`}>
                        Backend camera {camera.index} {camera.available ? 'available' : 'unavailable'}
                      </option>
                    ))}
                </select>
              </div>

              <div className="flex flex-col gap-1.5">
                <label className="text-[9px] font-mono tracking-widest text-white/40 uppercase">
                  Resolution Mode
                </label>
                <select
                  value={resolution}
                  onChange={(e) => setResolution(e.target.value)}
                  className="bg-[#050505] border border-white/10 text-xs font-mono text-white/90 rounded px-3 py-2.5 focus:border-[#C5A059] outline-none transition-colors"
                >
                  <option value="640x480@30">640x480 @ 30fps</option>
                  <option value="1280x720@30">1280x720 @ 30fps</option>
                  <option value="1920x1080@30">1920x1080 @ 30fps</option>
                </select>
              </div>

              <div className="flex flex-col gap-1.5">
                <label className="text-[9px] font-mono tracking-widest text-white/40 uppercase">
                  Estimation Profiling
                </label>
                <select
                  value={runtimeSettings?.active_mode ?? backendMetrics.mode}
                  onChange={(e) =>
                    updateBackendMode(e.target.value as 'Fast' | 'Balanced' | 'Accurate' | 'Adaptive')
                  }
                  disabled={isSettingsBusy || modeTransition || !backendConnected}
                  className="bg-[#050505] border border-white/10 text-xs font-mono text-white/90 rounded px-3 py-2.5 focus:border-[#C5A059] outline-none transition-colors"
                >
                  <option value="Fast">Fast</option>
                  <option value="Balanced">Balanced</option>
                  <option value="Accurate">Accurate</option>
                  <option value="Adaptive">Adaptive</option>
                </select>
              </div>
            </div>

            <button
              onClick={() => void handleRestart()}
              disabled={isCameraBusy || !canControlSelectedCamera}
              aria-label="Restart selected camera with selected resolution"
              className="w-full py-2 rounded border border-white/10 text-[10px] uppercase font-mono tracking-wider text-white/90 hover:bg-white/5 hover:text-[#C5A059] transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
            >
              Restart With Selection
            </button>

            {(deviceCameraHook.error ||
              (!browserLocalActive && cameraHook.error) ||
              (!browserLocalActive && runtimeSettingsHook.error) ||
              (!browserLocalActive && liveMetricsHook.error) ||
              snapshotState === 'error') && (
              <div className="flex items-start gap-2 px-3 py-2 bg-red-950/20 border border-red-500/30 rounded text-[10px] text-red-200" role="alert">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                {deviceCameraHook.error ??
                  (!browserLocalActive ? cameraHook.error : null) ??
                  (!browserLocalActive ? runtimeSettingsHook.error : null) ??
                  (!browserLocalActive ? liveMetricsHook.error : null) ??
                  'Snapshot export failed. Check that a camera frame is available.'}
              </div>
            )}
            {deviceCameraHook.backendUploadWarning && browserLocalActive ? (
              <div className="flex items-start gap-2 px-3 py-2 bg-amber-300/5 border border-amber-300/25 rounded text-[10px] text-amber-100" role="status">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                Browser-local estimation is active. Backend features will reconnect when available.
              </div>
            ) : null}

            {/* Toggle lists */}
            <div className="flex flex-col gap-3 mt-2 pt-3.5 border-t border-white/5">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-xs text-white/70">Value display</span>
                  <span className="ml-2 font-mono text-[9px] uppercase text-[#C5A059]">{rawOutput ? 'Raw' : 'Filtered'}</span>
                </div>
                <button
                  onClick={() => setRawOutput(!rawOutput)}
                  role="switch"
                  aria-checked={rawOutput}
                  aria-label="Show raw values instead of filtered values"
                  className="text-[#C5A059] cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059]"
                >
                  {rawOutput ? <ToggleRight className="w-8 h-8" /> : <ToggleLeft className="w-8 h-8 text-white/20" />}
                </button>
              </div>

              <div className="flex items-center justify-between">
                <span className="text-xs text-white/70">Yaw Angle Compensation</span>
                <button
                  onClick={toggleYawCorrection}
                  disabled={isSettingsBusy || !backendConnected}
                  role="switch"
                  aria-checked={yawCorrection}
                  aria-label="Toggle backend yaw correction"
                  className="text-[#C5A059] cursor-pointer disabled:opacity-40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059]"
                >
                  {yawCorrection ? <ToggleRight className="w-8 h-8" /> : <ToggleLeft className="w-8 h-8 text-white/20" />}
                </button>
              </div>

              <div className="flex items-center justify-between">
                <span className="text-xs text-white/70">Mirrored Lens Preview</span>
                <button role="switch" aria-checked={mirroredPreview} onClick={() => {
                  setMirroredPreview(!mirroredPreview);
                  onLogAdd('INFO', `Display mirroring ${!mirroredPreview ? 'enabled' : 'disabled'} locally.`);
                }} aria-label="Toggle CSS-only mirrored preview" className="text-[#C5A059] cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059]">
                  {mirroredPreview ? <ToggleRight className="w-8 h-8" /> : <ToggleLeft className="w-8 h-8 text-white/20" />}
                </button>
              </div>
            </div>
          </div>

          {/* Measurement Quality Card */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col gap-3.5 shadow-md">
            <div className="text-[9px] font-mono tracking-widest text-white/40 border-b border-white/5 pb-2 uppercase">
              Measurement Diagnostics
            </div>

            <div className="px-3 py-2 bg-[#050505] border border-white/10 rounded text-[10px] font-mono text-[#C5A059] uppercase tracking-wider">
              {guidanceState}
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col p-2.5 bg-[#050505] border border-white/10 rounded">
                <span className="text-[8px] font-mono text-white/40 mb-1 uppercase">Stability State</span>
                <span className="text-xs font-mono font-bold text-white/95">
                  {measurementStatus?.stability_state ?? 'NO_FACE'}
                </span>
              </div>

              <div className="flex flex-col p-2.5 bg-[#050505] border border-white/10 rounded">
                <span className="text-[8px] font-mono text-white/40 mb-1 uppercase">Likely range</span>
                <span className="text-xs font-mono font-bold text-white/95">
                  {measurementStatus?.likely_lower_distance_m !== null &&
                  measurementStatus?.likely_lower_distance_m !== undefined &&
                  measurementStatus?.likely_upper_distance_m !== null &&
                  measurementStatus?.likely_upper_distance_m !== undefined
                    ? `${measurementStatus.likely_lower_distance_m.toFixed(2)}-${measurementStatus.likely_upper_distance_m.toFixed(2)} m`
                    : '--'}
                </span>
              </div>
            </div>

            {activeWarnings.length ? (
              <div className="px-3 py-2 bg-[#050505] border border-white/10 rounded text-[9px] font-mono text-white/50 uppercase tracking-wider">
                {activeWarnings.join(' / ')}
              </div>
            ) : null}

            <div className="flex justify-between items-end mt-1">
              <div className="flex flex-col">
                <span className="text-[11px] text-white/50">Active processing mode</span>
                <span className="text-xs font-mono font-bold text-white/90 mt-1">
                  {runtimeSettings?.active_mode ?? backendMetrics.mode}
                </span>
              </div>
              <div className="px-2.5 py-0.5 bg-white/5 border border-white/10 text-[8px] font-mono text-[#C5A059] rounded uppercase tracking-wider">
                {modeTransition ? 'Applying' : 'Local geometry'}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 mt-2">
              <div className="flex flex-col p-2.5 bg-[#050505] border border-white/10 rounded">
                <span className="text-[8px] font-mono text-white/40 mb-1 uppercase">Head Deviation</span>
                <span className="text-xs font-mono font-bold text-white/95">
                  {liveMetrics.headYaw?.toFixed(1) ?? '--'}° <span className="text-[9px] text-white/40 font-normal">Yaw</span>
                </span>
              </div>

              <div className="flex flex-col p-2.5 bg-[#050505] border border-white/10 rounded border-l-2 border-l-[#C5A059]">
                <span className="text-[8px] font-mono text-white/40 mb-1 uppercase">Measurement status</span>
                <span className="text-xs font-mono font-bold text-[#C5A059]">
                  {backendMetrics.measurement.valid ? 'VALID' : backendMetrics.status.replaceAll('_', ' ').toUpperCase()}
                </span>
              </div>
            </div>
          </div>

        </div>
      </div>

      {!isLive ? (
        <InlineState title="Camera is stopped" detail="Press Start and allow camera access to begin displaying estimated measurements." />
      ) : !measurementStatus?.valid ? (
        <InlineState
          tone={liveProcessingAvailable ? 'warning' : 'offline'}
          title={liveProcessingAvailable ? 'No valid face measurement' : 'Backend connection unavailable'}
          detail={liveProcessingAvailable ? 'Keep one full face visible and face the camera. Empty measurements are never replaced with fabricated values.' : 'Live metrics will reconnect automatically when the backend returns.'}
        />
      ) : null}

      {/* Metrics Row (Col 1-12) */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        {/* Metric Card: Distance */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
          <MetricTooltip label="Estimated distance from the camera plane, calculated from calibrated focal length and apparent face width.">
            <span className="text-[9px] font-mono tracking-wider text-white/40 uppercase">{rawOutput ? 'Raw estimated distance' : 'Filtered estimated distance'}</span>
          </MetricTooltip>
          <div className="flex items-baseline gap-1">
            <span className="text-xl font-mono font-bold text-[#C5A059] tracking-tight">
              {isLive && liveMetrics.distance !== null ? liveMetrics.distance.toFixed(2) : '--'}
            </span>
            <span className="text-[10px] text-white/40">m</span>
          </div>
        </div>

        {/* Metric Card: Deviation */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
          <MetricTooltip label="Approximate horizontal deviation from the camera centre. The sign is calculated on the unmirrored frame.">
            <span className="text-[9px] font-mono tracking-wider text-white/40 uppercase">{rawOutput ? 'Raw horizontal deviation' : 'Filtered horizontal deviation'}</span>
          </MetricTooltip>
          <div className="flex items-baseline gap-1">
            <span className="text-xl font-mono font-bold text-white/90 tracking-tight">
              {isLive && liveMetrics.deviation !== null ? `${Math.abs(liveMetrics.deviation).toFixed(1)}°` : '--'}
            </span>
            <span className="text-[10px] text-[#C5A059]">angle</span>
          </div>
        </div>

        {/* Metric Card: Lateral Offset */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
          <span className="text-[9px] font-mono tracking-wider text-white/40 mb-1 uppercase">Lateral Offset</span>
          <div className="flex items-baseline gap-1">
            <span className="text-xl font-mono font-bold text-white/90 tracking-tight">
              {isLive && liveMetrics.lateralOffset !== null ? Math.abs(liveMetrics.lateralOffset).toFixed(2) : '--'}
            </span>
            <span className="text-[10px] text-white/40">m</span>
          </div>
        </div>

        {/* Metric Card: Quality */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col relative overflow-hidden group border-l-2 border-l-[#C5A059] shadow-sm">
          <MetricTooltip label="Measurement quality combines detection, calibration, face size, pose, jitter, and tracking continuity. It is not an accuracy guarantee.">
            <span className="text-[9px] font-mono tracking-wider text-white/40 uppercase">Measurement quality</span>
          </MetricTooltip>
          <div className="flex items-baseline gap-1">
            <span className="text-xl font-mono font-bold text-[#C5A059] tracking-tight">
              {isLive ? `${liveMetrics.quality}%` : '--'}
            </span>
          </div>
        </div>

        {/* Metric Card: FPS */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col relative overflow-hidden shadow-sm">
          <span className="text-[9px] font-mono tracking-wider text-white/40 mb-1 uppercase">Processing FPS</span>
          <div className="flex items-baseline gap-1">
            <span className="text-xl font-mono font-bold text-white/90 tracking-tight">
              {isLive ? liveMetrics.fps.toFixed(1) : '0.0'}
            </span>
          </div>
        </div>

        {/* Metric Card: Latency */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col relative overflow-hidden shadow-sm">
          <span className="text-[9px] font-mono tracking-wider text-white/40 mb-1 uppercase">System Latency</span>
          <div className="flex items-baseline gap-1">
            <span className="text-xl font-mono font-bold text-white/90 tracking-tight">
              {isLive ? liveMetrics.latency.toFixed(1) : '--'}
            </span>
            <span className="text-[10px] text-white/40">ms</span>
          </div>
        </div>
      </div>

      {/* Bottom Section: Telemetry Graph */}
      <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col gap-3.5 shadow-md">
        <div className="flex justify-between items-center border-b border-white/5 pb-2">
          <span className="text-[10px] font-mono tracking-widest text-white/40">
            DISTANCE TELEMETRY WAVEFORM (15s WINDOW)
          </span>
          
          <div className="flex gap-4">
            <div className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-white/20" />
              <span className="text-[9px] font-mono text-white/40 uppercase">Raw Output</span>
            </div>
            
            <div className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-[#C5A059]" />
              <span className="text-[9px] font-mono text-[#C5A059] uppercase">Filtered Geometry</span>
            </div>
          </div>
        </div>

        {/* Graphical Render */}
        <div className="relative w-full h-32 bg-[#050505] rounded-lg border border-white/10 overflow-hidden">
          {/* Horizontal Grid lines */}
          <div className="absolute inset-0 flex flex-col justify-between opacity-5 pointer-events-none p-2">
            <div className="w-full h-px bg-white" />
            <div className="w-full h-px bg-white" />
            <div className="w-full h-px bg-white" />
            <div className="w-full h-px bg-white" />
          </div>

          {/* SVG Multi-line Chart using dynamic points state */}
          {history.filtered.length >= 2 ? <svg className="absolute inset-0 w-full h-full p-2" preserveAspectRatio="none" viewBox="0 0 1000 100" aria-label="Raw and filtered estimated distance over the last 15 seconds">
            {/* Raw noisy points polyline */}
            <polyline
              className="stroke-white/10 fill-none"
              points={history.raw.map((v, i) => `${(i / (history.raw.length - 1)) * 1000},${100 - ((v - 1.2) / 1.5) * 100}`).join(' ')}
              strokeWidth="1"
            />
            
            {/* Filtered clean line */}
            <path
              className="stroke-[#C5A059] fill-none"
              d={`M ` + history.filtered.map((v, i) => `${(i / (history.filtered.length - 1)) * 1000},${100 - ((v - 1.2) / 1.5) * 100}`).join(' L ')}
              strokeWidth="2"
            />
          </svg> : (
            <div className="absolute inset-0 flex items-center justify-center px-4 text-center font-mono text-[9px] uppercase tracking-wider text-white/30">
              Waiting for valid distance samples
            </div>
          )}
        </div>
      </div>

      {/* Footer Disclaimer */}
      <footer className="pt-4 flex justify-center">
        <div className="flex items-center gap-1.5 text-[10px] text-white/30 tracking-wide font-mono">
          <Lock className="w-3.5 h-3.5 text-[#C5A059]" />
          <span>
            {browserLocalActive
              ? 'INFERENCE RUNS IN THIS BROWSER. CAMERA FRAMES ARE NOT STORED BY DEFAULT.'
              : 'INFERENCE RUNS ON THE PAIRED LOCAL BACKEND. CAMERA FRAMES ARE NOT STORED BY DEFAULT.'}
          </span>
        </div>
      </footer>
    </div>
  );
};

function parseResolution(value: string): { width: number; height: number; fps: number } {
  const match = /^(\d+)x(\d+)@(\d+)$/.exec(value);
  if (!match) return { width: 640, height: 480, fps: 30 };
  return {
    width: Number(match[1]),
    height: Number(match[2]),
    fps: Number(match[3]),
  };
}
