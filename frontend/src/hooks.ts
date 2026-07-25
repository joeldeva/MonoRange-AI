import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  BackendHealth,
  BenchmarkSessionResponse,
  BenchmarkStartRequest,
  CameraInfo,
  CameraStartRequest,
  CameraStatusResponse,
  CalibrationCompleteResponse,
  CalibrationProfilesResponse,
  CalibrationSessionStatusResponse,
  CalibrationStartRequest,
  MetricsSnapshotResponse,
  RuntimeSettingsPatch,
  RuntimeSettingsResponse,
  WS_URL,
  cancelCalibration,
  completeCalibration,
  exportBenchmarkCsv,
  exportBenchmarkJson,
  activateCalibrationProfile,
  deleteCalibrationProfile,
  fetchBenchmarkSession,
  fetchCameraStatus,
  fetchCalibrationStatus,
  fetchCurrentMetrics,
  fetchHealth,
  fetchRuntimeSettings,
  listCalibrationProfiles,
  listCameras,
  patchRuntimeSettings,
  resetBenchmarkRun,
  restartCamera,
  startBenchmarkRun,
  startCalibration,
  startCamera,
  stopBenchmarkRun,
  stopCamera,
} from './api';

type LoadState = 'idle' | 'loading' | 'success' | 'error';

export function useBackendHealth() {
  const [health, setHealth] = useState<BackendHealth | null>(null);
  const [state, setState] = useState<LoadState>('idle');
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setState('loading');
    try {
      const payload = await fetchHealth();
      setHealth(payload);
      setError(null);
      setState('success');
    } catch (err) {
      setHealth(null);
      setError(err instanceof Error ? err.message : 'Backend health unavailable');
      setState('error');
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = window.setInterval(refresh, 5000);
    return () => window.clearInterval(id);
  }, [refresh]);

  return { health, connected: state === 'success', state, error, refresh };
}

export function useCameraStatus() {
  const [status, setStatus] = useState<CameraStatusResponse | null>(null);
  const [cameras, setCameras] = useState<CameraInfo[]>([]);
  const [state, setState] = useState<LoadState>('idle');
  const [error, setError] = useState<string | null>(null);

  const refreshStatus = useCallback(async () => {
    try {
      const cameraStatus = await fetchCameraStatus();
      setStatus(cameraStatus);
      setError(null);
      setState('success');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Camera status unavailable');
      setState('error');
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [cameraStatus, cameraList] = await Promise.all([fetchCameraStatus(), listCameras()]);
      setStatus(cameraStatus);
      setCameras(cameraList.cameras);
      setError(null);
      setState('success');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Camera status unavailable');
      setState('error');
    }
  }, []);

  const runCameraCommand = useCallback(
    async (command: 'start' | 'stop' | 'restart', request?: CameraStartRequest) => {
      setState('loading');
      try {
        const next =
          command === 'start'
            ? await startCamera(request ?? { index: 0 })
            : command === 'restart'
              ? await restartCamera(request ?? { index: 0 })
              : await stopCamera();
        setStatus(next);
        setError(null);
        setState('success');
        return next;
      } catch (err) {
        setError(err instanceof Error ? err.message : `Camera ${command} failed`);
        setState('error');
        return null;
      }
    },
    [],
  );

  useEffect(() => {
    refresh();
    const id = window.setInterval(refreshStatus, 3000);
    return () => window.clearInterval(id);
  }, [refresh, refreshStatus]);

  return { status, cameras, state, error, refresh, runCameraCommand };
}

export function useLiveMetrics() {
  const [snapshot, setSnapshot] = useState<MetricsSnapshotResponse | null>(null);
  const [state, setState] = useState<LoadState>('idle');
  const [error, setError] = useState<string | null>(null);
  const [socketState, setSocketState] = useState<'connecting' | 'open' | 'closed'>('closed');
  const reconnectAttempt = useRef(0);
  const stopRef = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const payload = await fetchCurrentMetrics();
      setSnapshot(payload);
      setError(null);
      setState('success');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Live metrics unavailable');
      setState('error');
    }
  }, []);

  useEffect(() => {
    stopRef.current = false;
    refresh();
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;

    const connect = () => {
      if (stopRef.current) return;
      setSocketState('connecting');
      socket = new WebSocket(WS_URL);
      socket.onopen = () => {
        reconnectAttempt.current = 0;
        setSocketState('open');
        setState('success');
        setError(null);
        void refresh();
      };
      socket.onmessage = (event) => {
        try {
          setSnapshot(JSON.parse(event.data) as MetricsSnapshotResponse);
        } catch {
          setError('Metrics payload parse failed');
        }
      };
      socket.onerror = () => {
        setSocketState('closed');
        socket?.close();
      };
      socket.onclose = () => {
        setSocketState('closed');
        setSnapshot(null);
        setError('Metrics connection lost. Reconnecting...');
        setState('error');
        if (stopRef.current) return;
        reconnectAttempt.current += 1;
        const delay = Math.min(10000, 500 * 2 ** Math.min(5, reconnectAttempt.current));
        reconnectTimer = window.setTimeout(connect, delay);
      };
    };

    connect();
    return () => {
      stopRef.current = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [refresh]);

  return { snapshot, state, error, socketState, connected: socketState === 'open', refresh };
}

export function useSettings() {
  const [settings, setSettings] = useState<RuntimeSettingsResponse | null>(null);
  const [state, setState] = useState<LoadState>('idle');
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const payload = await fetchRuntimeSettings();
      setSettings(payload);
      setError(null);
      setState('success');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Runtime settings unavailable');
      setState('error');
    }
  }, []);

  const patch = useCallback(async (request: RuntimeSettingsPatch) => {
    setState('loading');
    try {
      const payload = await patchRuntimeSettings(request);
      setSettings(payload);
      setError(null);
      setState('success');
      return payload;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Runtime settings update failed');
      setState('error');
      return null;
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { settings, state, error, refresh, patch };
}

export function useCalibration() {
  const [status, setStatus] = useState<CalibrationSessionStatusResponse | null>(null);
  const [profiles, setProfiles] = useState<CalibrationProfilesResponse['profiles']>([]);
  const [completeResult, setCompleteResult] = useState<CalibrationCompleteResponse | null>(null);
  const [state, setState] = useState<LoadState>('idle');
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [session, profileList] = await Promise.all([
        fetchCalibrationStatus(),
        listCalibrationProfiles(),
      ]);
      setStatus(session);
      setProfiles(profileList.profiles);
      setError(
        profileList.warning === 'calibration_json_corrupt'
          ? 'Saved calibration data was corrupt and has been quarantined. No profiles were loaded.'
          : profileList.warning,
      );
      setState('success');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Calibration unavailable');
      setState('error');
    }
  }, []);

  const start = useCallback(async (request: CalibrationStartRequest) => {
    setState('loading');
    try {
      const payload = await startCalibration(request);
      setStatus(payload);
      setError(null);
      setState('success');
      return payload;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Calibration start failed');
      setState('error');
      return null;
    }
  }, []);

  const cancel = useCallback(async () => {
    const payload = await cancelCalibration();
    setStatus(payload);
    return payload;
  }, []);

  const complete = useCallback(async () => {
    const payload = await completeCalibration();
    setCompleteResult(payload);
    await refresh();
    return payload;
  }, [refresh]);

  const activate = useCallback(
    async (profileId: string) => {
      setState('loading');
      try {
        await activateCalibrationProfile(profileId);
        await refresh();
        setState('success');
        return true;
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Profile activation failed');
        setState('error');
        return false;
      }
    },
    [refresh],
  );

  const remove = useCallback(
    async (profileId: string) => {
      setState('loading');
      try {
        await deleteCalibrationProfile(profileId);
        await refresh();
        setState('success');
        return true;
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Profile delete failed');
        setState('error');
        return false;
      }
    },
    [refresh],
  );

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (status?.state !== 'collecting') return;
    const id = window.setInterval(refresh, 1000);
    return () => window.clearInterval(id);
  }, [refresh, status?.state]);

  return {
    status,
    profiles,
    completeResult,
    state,
    error,
    refresh,
    start,
    cancel,
    complete,
    activate,
    remove,
  };
}

export function useBenchmarkSession(_: MetricsSnapshotResponse | null) {
  const [session, setSession] = useState<BenchmarkSessionResponse | null>(null);
  const [state, setState] = useState<LoadState>('idle');
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const payload = await fetchBenchmarkSession();
      setSession(payload);
      setError(null);
      setState('success');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Benchmark session unavailable');
      setState('error');
    }
  }, []);

  const start = useCallback(async (request: BenchmarkStartRequest) => {
    setState('loading');
    try {
      const payload = await startBenchmarkRun(request);
      setSession(payload);
      setError(null);
      setState('success');
      return payload;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Benchmark start failed');
      setState('error');
      return null;
    }
  }, []);

  const stop = useCallback(async () => {
    const payload = await stopBenchmarkRun();
    setSession(payload);
    return payload;
  }, []);

  const reset = useCallback(async () => {
    const payload = await resetBenchmarkRun();
    setSession(payload);
    return payload;
  }, []);

  const exportCsv = useCallback(() => exportBenchmarkCsv(), []);
  const exportJson = useCallback(() => exportBenchmarkJson(), []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (session?.state !== 'running') return;
    const id = window.setInterval(refresh, 1000);
    return () => window.clearInterval(id);
  }, [refresh, session?.state]);

  const summary = useMemo(
    () => ({
      sampleCount: session?.summary.sample_count ?? 0,
      avgDetectorFps: session?.summary.average_fps ?? null,
    }),
    [session],
  );

  return {
    running: session?.state === 'running',
    session,
    samples: session?.samples ?? [],
    summary,
    state,
    error,
    refresh,
    start,
    stop,
    reset,
    exportCsv,
    exportJson,
  };
}
