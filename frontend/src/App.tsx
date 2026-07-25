/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useCallback, useEffect, useState } from 'react';
import { ActiveScreen, EstimationSettings, LogEntry } from './types';
import { Sidebar } from './components/Sidebar';
import { LiveEstimation } from './components/LiveEstimation';
import { Calibration } from './components/Calibration';
import { AccuracyLab } from './components/AccuracyLab';
import { PerformanceTelemetry } from './components/PerformanceTelemetry';
import { SettingsPanel } from './components/SettingsPanel';
import { HelpCircle, RotateCcw } from 'lucide-react';
import { HowItWorksDrawer } from './components/HowItWorksDrawer';
import { StatusIndicator } from './components/UiStates';
import { useDeviceCamera } from './deviceCamera';
import {
  BackendMetrics,
  bootstrapMetrics,
  MeasurementStatusResponse,
} from './api';
import { LocalVisionMetrics } from './localVision';
import {
  useBackendHealth,
  useBenchmarkSession,
  useCalibration,
  useCameraStatus,
  useLiveMetrics,
  useSettings,
} from './hooks';

const MAX_LOG_ENTRIES = 500;
const DEFAULT_ESTIMATION_SETTINGS: EstimationSettings = {
  lensUndistortion: true,
  frameIntervals: 33,
  overlayTheme: 'High Contrast (Sky)',
  showCrosshairs: true,
  confidenceThreshold: 0.75,
  faceWidthAssumption: 145,
  emaAlpha: 0.15,
  outlierThreshold: 2.5,
  maxReliableDistance: 5.0,
  enableYawPitchComp: true,
  autoDropFrames: false,
};

export default function App() {
  const [activeScreen, setActiveScreen] = useState<ActiveScreen>('live');
  const [howItWorksOpen, setHowItWorksOpen] = useState(false);
  const [resetVersion, setResetVersion] = useState(0);
  const [isResetting, setIsResetting] = useState(false);
  const [backendMetrics] = useState<BackendMetrics>(bootstrapMetrics);
  const backendHealth = useBackendHealth();
  const cameraStatus = useCameraStatus();
  const deviceCamera = useDeviceCamera();
  const liveMetrics = useLiveMetrics();
  const runtimeSettings = useSettings();
  const calibration = useCalibration();
  const benchmarkSession = useBenchmarkSession(liveMetrics.snapshot);
  const localVisionMetrics = deviceCamera.localMetrics;
  const localMeasurementStatus = localVisionMetrics
    ? toLocalMeasurementStatus(localVisionMetrics)
    : null;
  const measurementStatus =
    deviceCamera.state === 'streaming' && localMeasurementStatus
      ? localMeasurementStatus
      : liveMetrics.snapshot?.measurement ?? null;
  const metricsSnapshot = liveMetrics.snapshot;
  const isBackendConnected = backendHealth.connected || liveMetrics.connected;
  const systemUsable = isBackendConnected || deviceCamera.supported;
  const systemStatus: 'connected' | 'disconnected' = systemUsable
    ? 'connected'
    : 'disconnected';

  useEffect(() => {
    if (!liveMetrics.connected) return;
    void Promise.all([
      cameraStatus.refresh(),
      runtimeSettings.refresh(),
      calibration.refresh(),
      benchmarkSession.refresh(),
    ]);
  }, [
    benchmarkSession.refresh,
    calibration.refresh,
    cameraStatus.refresh,
    liveMetrics.connected,
    runtimeSettings.refresh,
  ]);

  // Shared Core Configuration State
  const [settings, setSettings] = useState<EstimationSettings>(DEFAULT_ESTIMATION_SETTINGS);

  // Dynamic system logs buffer
  const [logs, setLogs] = useState<LogEntry[]>([
    { id: '1', timestamp: '00:00:00.000', level: 'INFO', message: 'Frontend initialized. Waiting for backend health.' },
  ]);

  const addLog = (level: 'INFO' | 'WARN' | 'ERROR', message: string) => {
    const now = new Date();
    const timeStr = now.toTimeString().split(' ')[0] + '.' + String(now.getMilliseconds()).padStart(3, '0');
    setLogs((prev) => [
      ...prev.slice(-(MAX_LOG_ENTRIES - 1)),
      { id: String(Date.now()), timestamp: timeStr, level, message },
    ]);
  };

  const clearLogs = () => {
    setLogs([]);
  };

  const closeHowItWorks = useCallback(() => setHowItWorksOpen(false), []);

  const resetSystem = async () => {
    if (isResetting) return;
    setIsResetting(true);
    const operations: Promise<unknown>[] = [
      deviceCamera.stop(),
      cameraStatus.runCameraCommand('stop'),
      runtimeSettings.patch({ active_mode: 'Balanced', yaw_correction_enabled: true }),
    ];
    if (calibration.status?.state === 'collecting') operations.push(calibration.cancel());
    if (benchmarkSession.running || benchmarkSession.session?.samples.length) {
      operations.push(benchmarkSession.reset());
    }
    const results = await Promise.allSettled(operations);
    const failed = results.some((result) => result.status === 'rejected' || result.value === null);
    setSettings(DEFAULT_ESTIMATION_SETTINGS);
    setResetVersion((value) => value + 1);
    setActiveScreen('live');
    setLogs([
      {
        id: String(Date.now()),
        timestamp: new Date().toTimeString().split(' ')[0] + '.000',
        level: failed ? 'WARN' : 'INFO',
        message: failed
          ? 'System reset completed with one or more backend actions unavailable.'
          : 'System reset: camera stopped, transient sessions cleared, and display defaults restored.',
      },
    ]);
    setIsResetting(false);
  };

  // Helper to resolve title
  const getScreenTitle = () => {
    switch (activeScreen) {
      case 'live':
        return 'Live Estimation';
      case 'calibration':
        return 'Sequence Calibration';
      case 'analytics':
        return 'Accuracy Lab';
      case 'performance':
        return 'Performance Telemetry';
      case 'settings':
        return 'System Settings';
    }
  };

  const liveBackendMetrics: BackendMetrics = localVisionMetrics && deviceCamera.state === 'streaming'
    ? toLocalBackendMetrics(localVisionMetrics, backendMetrics, deviceCamera.backendUploadWarning)
    : measurementStatus
    ? {
        ...backendMetrics,
        frame_width:
          metricsSnapshot?.camera_status.latest_frame_width ??
          metricsSnapshot?.camera_status.requested_width ??
          backendMetrics.frame_width,
        frame_height:
          metricsSnapshot?.camera_status.latest_frame_height ??
          metricsSnapshot?.camera_status.requested_height ??
          backendMetrics.frame_height,
        camera_connected: metricsSnapshot?.camera_status.state === 'running',
        detector_fps: metricsSnapshot?.detector_fps ?? backendMetrics.detector_fps,
        capture_fps: metricsSnapshot?.camera_fps ?? backendMetrics.capture_fps,
        rendered_fps: metricsSnapshot?.rendered_fps ?? backendMetrics.rendered_fps,
        latency_ms: metricsSnapshot?.end_to_end_latency_ms ?? backendMetrics.latency_ms,
        cpu_percent: metricsSnapshot?.system.cpu_percent ?? null,
        memory_rss_mb: metricsSnapshot?.system.memory_rss_mb ?? null,
        dropped_frames: metricsSnapshot?.dropped_frames ?? 0,
        confidence: measurementStatus.quality_score / 100,
        mode: metricsSnapshot?.active_mode ?? backendMetrics.mode,
        scheduler: metricsSnapshot?.scheduler ?? backendMetrics.scheduler,
        warnings: metricsSnapshot?.warnings ?? [],
        status: metricsSnapshot?.face_status ?? measurementStatus.stability_state,
        face_present: Boolean(metricsSnapshot?.selected_face),
        detection: {
          yaw_rad: measurementStatus.yaw_rad,
        },
        measurement: {
          distance_m:
            measurementStatus.filtered_distance_m ?? measurementStatus.yaw_corrected_distance_m,
          horizontal_angle_deg: measurementStatus.filtered_angle_deg ?? measurementStatus.angle_deg,
          lateral_offset_m: measurementStatus.lateral_offset_m,
          valid: measurementStatus.valid,
          reason: measurementStatus.rejection_reason ?? measurementStatus.correction_skip_reason,
        },
      }
    : {
        ...backendMetrics,
        status:
            liveMetrics.socketState === 'connecting'
            ? 'metrics_reconnecting'
            : 'metrics_disconnected',
        warnings: liveMetrics.error ? [liveMetrics.error] : [],
      };

  return (
    <div className="min-h-screen bg-[#050505] text-[#F5F5F5] flex select-none font-sans antialiased relative overflow-x-hidden">
      {/* Exquisite ambient glow from the dolomites peak series */}
      <div className="absolute top-[-10%] right-[-5%] w-[600px] h-[600px] bg-gradient-to-br from-[#1A1815] to-transparent rounded-full blur-[120px] opacity-60 pointer-events-none z-0"></div>

      {/* Vertical Floating Nav Dock */}
      <Sidebar
        activeScreen={activeScreen}
        setActiveScreen={setActiveScreen}
        systemStatus={systemStatus}
      />

      {/* Main Container */}
      <main className="min-w-0 flex-1 ml-0 pb-24 md:ml-24 md:pb-0 flex flex-col min-h-screen relative z-10">
        {/* Top Header */}
        <header className="min-h-16 border-b border-white/10 bg-[#050505]/80 backdrop-blur sticky top-0 flex justify-between items-center gap-3 px-3 py-2 sm:px-6 z-40">
          <div className="flex min-w-0 items-center gap-3">
            <div className="w-5 h-5 border-2 border-[#C5A059] rounded-sm flex items-center justify-center">
              <div className="w-1 h-1 bg-[#C5A059]"></div>
            </div>
            <div className="flex flex-col">
              <span className="text-[11px] font-bold tracking-[0.3em] uppercase text-[#F5F5F5]">MonoRange</span>
              <span className="hidden text-[8px] font-mono tracking-widest text-[#C5A059] uppercase sm:block">System Intelligence</span>
            </div>
            
            <div className="hidden h-6 w-px bg-white/10 mx-2 sm:block" />
            
            <h1 className="hidden text-sm font-serif italic text-white/90 tracking-wide font-normal sm:block">
              {getScreenTitle()}
            </h1>
          </div>

          {/* User & Help Controls */}
          <div className="flex items-center gap-2">
            <StatusIndicator
              tone={isBackendConnected ? 'ready' : deviceCamera.supported ? 'warning' : liveMetrics.socketState === 'connecting' || backendHealth.state === 'loading' ? 'working' : 'offline'}
              label={isBackendConnected ? 'Ready' : deviceCamera.supported ? 'Browser ready' : liveMetrics.socketState === 'connecting' ? 'Reconnecting' : 'Offline'}
            />
            <button
              type="button"
              onClick={() => void resetSystem()}
              disabled={isResetting}
              className="hidden items-center gap-1.5 rounded border border-white/10 px-2.5 py-1.5 font-mono text-[9px] uppercase tracking-wider text-white/60 transition-colors hover:border-[#C5A059]/40 hover:text-[#C5A059] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059] disabled:opacity-40 sm:flex"
              title="Stop active work and restore system defaults"
            >
              <RotateCcw className={`h-3.5 w-3.5 ${isResetting ? 'animate-spin' : ''}`} />
              Reset system
            </button>
            <button
              type="button"
              onClick={() => setHowItWorksOpen(true)}
              className="p-2 text-[#888888] hover:text-[#C5A059] transition-colors hover:bg-white/5 rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#C5A059]"
              title="How MonoRange AI works"
              aria-label="Open How it works"
            >
              <HelpCircle className="w-4 h-4" />
            </button>
          </div>
        </header>

        {/* Dynamic page container */}
        <div className="flex-1 p-3 sm:p-6 max-w-7xl w-full mx-auto">
          {activeScreen === 'live' && (
            <LiveEstimation
              settings={settings}
              backendMetrics={liveBackendMetrics}
              measurementStatus={measurementStatus}
              guidanceState={measurementStatus?.guidance_state ?? 'Pose unavailable - using basic estimate'}
              backendConnected={isBackendConnected}
              cameraHook={cameraStatus}
              deviceCameraHook={deviceCamera}
              runtimeSettingsHook={runtimeSettings}
              liveMetricsHook={liveMetrics}
              onLogAdd={addLog}
              resetVersion={resetVersion}
              onResetSystem={() => void resetSystem()}
              isResetting={isResetting}
            />
          )}

          {activeScreen === 'calibration' && (
            <Calibration
              settings={settings}
              backendMetrics={liveBackendMetrics}
              calibrationHook={calibration}
              cameraHook={cameraStatus}
              deviceCameraHook={deviceCamera}
              onLogAdd={addLog}
            />
          )}

          {activeScreen === 'analytics' && (
            <AccuracyLab
              backendMetrics={liveBackendMetrics}
              benchmarkHook={benchmarkSession}
              onLogAdd={addLog}
            />
          )}

          {activeScreen === 'performance' && (
            <PerformanceTelemetry
              logs={logs}
              backendMetrics={liveBackendMetrics}
              onLogAdd={addLog}
              onLogsClear={clearLogs}
            />
          )}

          {activeScreen === 'settings' && (
            <SettingsPanel
              settings={settings}
              setSettings={setSettings}
              runtimeSettingsHook={runtimeSettings}
              onLogAdd={addLog}
            />
          )}
        </div>
      </main>
      <HowItWorksDrawer open={howItWorksOpen} onClose={closeHowItWorks} />
    </div>
  );
}

function toLocalBackendMetrics(
  metrics: LocalVisionMetrics,
  base: BackendMetrics,
  backendUploadWarning: string | null,
): BackendMetrics {
  return {
    ...base,
    sequence: Math.round(metrics.timestamp),
    camera_connected: true,
    frame_width: metrics.frameWidth,
    frame_height: metrics.frameHeight,
    detector_fps: metrics.detectorFps,
    capture_fps: metrics.detectorFps,
    rendered_fps: metrics.detectorFps,
    latency_ms: metrics.latencyMs,
    cpu_percent: null,
    memory_rss_mb: null,
    dropped_frames: 0,
    face_present: metrics.valid,
    confidence: metrics.qualityScore / 100,
    mode: 'Balanced',
    warnings: backendUploadWarning
      ? [...metrics.warnings, 'backend_offline_browser_local']
      : metrics.warnings,
    status: metrics.status,
    detection: { yaw_rad: null },
    measurement: {
      distance_m: metrics.filteredDistanceM ?? metrics.distanceM,
      horizontal_angle_deg: metrics.filteredAngleDeg ?? metrics.angleDeg,
      lateral_offset_m: metrics.lateralOffsetM,
      valid: metrics.valid,
      reason: metrics.rejectionReason ?? 'browser_local_estimator',
    },
  };
}

function toLocalMeasurementStatus(metrics: LocalVisionMetrics): MeasurementStatusResponse {
  const distance = metrics.filteredDistanceM ?? metrics.distanceM;
  const uncertainty = distance === null ? null : Math.max(0.15, distance * 0.12);
  return {
    raw_distance_m: metrics.distanceM,
    filtered_distance_m: metrics.filteredDistanceM,
    yaw_corrected_distance_m: null,
    angle_rad: degreesToRadiansOrNull(metrics.angleDeg),
    filtered_angle_rad: degreesToRadiansOrNull(metrics.filteredAngleDeg),
    angle_deg: metrics.angleDeg,
    filtered_angle_deg: metrics.filteredAngleDeg,
    lateral_offset_m: metrics.lateralOffsetM,
    correction_applied: false,
    correction_skip_reason: 'pose_unavailable_browser_local',
    guidance_state: metrics.guidanceState,
    quality_score: metrics.qualityScore,
    likely_lower_distance_m: distance !== null && uncertainty !== null ? Math.max(0, distance - uncertainty) : null,
    likely_upper_distance_m: distance !== null && uncertainty !== null ? distance + uncertainty : null,
    stability_state: metrics.valid ? 'TRACKING' : 'NO_FACE',
    active_warnings: metrics.warnings,
    latest_detection_age_s: metrics.valid ? Math.max(0, (Date.now() - metrics.timestamp) / 1000) : null,
    valid: metrics.valid,
    rejection_reason: metrics.rejectionReason,
    yaw_rad: null,
    pose_confidence: null,
  };
}

function degreesToRadiansOrNull(value: number | null): number | null {
  return value === null ? null : (value * Math.PI) / 180;
}
