/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useState } from 'react';
import { BenchmarkMetric } from '../types';
import { Download, Code, RotateCcw, Play } from 'lucide-react';
import { BackendMetrics } from '../api';
import { useBenchmarkSession } from '../hooks';

interface BenchmarkResult {
  id: string;
  sample_count: number;
  distance_mae_m: number | null;
  angle_mae_deg: number | null;
  avg_detector_fps: number | null;
  notes: string[];
}

interface AccuracyLabProps {
  backendMetrics: BackendMetrics;
  benchmarkHook: ReturnType<typeof useBenchmarkSession>;
  onLogAdd: (level: 'INFO' | 'WARN' | 'ERROR', message: string) => void;
}

export const AccuracyLab: React.FC<AccuracyLabProps> = ({
  backendMetrics,
  benchmarkHook,
  onLogAdd,
}) => {
  const [gtDistance, setGtDistance] = useState<number>(1.50);
  const [gtLateralOffset, setGtLateralOffset] = useState<number>(0.25);
  const [duration, setDuration] = useState<number>(30); // in seconds
  const [lightingLabel, setLightingLabel] = useState<string>('normal indoor');
  const [poseLabel, setPoseLabel] = useState<string>('front-facing');
  const [notes, setNotes] = useState<string>('');
  const [simulationMode, setSimulationMode] = useState<boolean>(false);
  const isRunning = benchmarkHook.running;
  const [elapsed, setElapsed] = useState<number>(0);

  const benchmarkResult: BenchmarkResult | null = benchmarkHook.session
    ? {
        id: benchmarkHook.session.session_id,
        sample_count: benchmarkHook.session.summary.valid_sample_count,
        distance_mae_m: benchmarkHook.session.summary.mean_absolute_distance_error_m,
        angle_mae_deg: benchmarkHook.session.summary.mean_absolute_angle_error_deg,
        avg_detector_fps: benchmarkHook.session.summary.average_fps,
        notes: benchmarkHook.session.test_case?.notes ? [benchmarkHook.session.test_case.notes] : [],
      }
    : null;

  // Dynamic log list for benchmark
  // Derived Angle: atan2(offset, distance)
  const calcAngle = Number((Math.atan2(gtLateralOffset, gtDistance) * (180 / Math.PI)).toFixed(2));
  const streamLog: BenchmarkMetric[] = benchmarkHook.samples.slice(-300).map((sample, index) => ({
    id: `${sample.timestamp}-${index}`,
    timestamp: sample.elapsed_seconds.toFixed(2),
    rawDist: sample.raw_distance_m,
    filteredDist: sample.filtered_distance_m,
    error: sample.filtered_distance_m === null ? null : sample.filtered_distance_m - gtDistance,
    delta: sample.filtered_angle_deg === null ? null : sample.filtered_angle_deg - calcAngle,
  }));
  const chartSamples = benchmarkHook.samples.slice(-120);
  const distancePoints = buildDistancePolyline(
    chartSamples.map((sample) => sample.filtered_distance_m),
    gtDistance,
  );
  const rawDistancePoints = buildDistancePolyline(
    chartSamples.map((sample) => sample.raw_distance_m),
    gtDistance,
  );
  const rawFilteredPairs = chartSamples
    .filter((sample) => sample.raw_distance_m !== null || sample.filtered_distance_m !== null)
    .slice(-24);

  const startBenchmark = async () => {
    setElapsed(0);
    if (simulationMode) {
      onLogAdd('WARN', 'Simulation mode is UI-only. No real benchmark session was recorded.');
      return;
    }
    if (isRunning) {
      await benchmarkHook.stop();
      onLogAdd('INFO', 'Benchmark stopped by user.');
      return;
    }
    onLogAdd('INFO', `Starting backend benchmark for ${duration} seconds. GT_Dist=${gtDistance}m.`);
    try {
      const result = await benchmarkHook.start({
        ground_truth_distance_m: gtDistance,
        ground_truth_lateral_offset_m: gtLateralOffset,
        lighting_label: lightingLabel,
        pose_label: poseLabel,
        selected_mode: backendMetrics.mode,
        calibration_profile_id: null,
        duration_seconds: duration,
        notes,
        simulation_mode: false,
        save_snapshots: false,
      });
      if (result) onLogAdd('INFO', `Benchmark started: session=${result.session_id}`);
    } catch (error) {
      onLogAdd('ERROR', error instanceof Error ? error.message : 'Benchmark request failed.');
    }
  };

  React.useEffect(() => {
    if (!isRunning) return;
    const timer = window.setInterval(() => {
      setElapsed((prev) => Math.min(duration, prev + 1));
      void benchmarkHook.refresh();
    }, 1000);
    return () => window.clearInterval(timer);
  }, [benchmarkHook, duration, isRunning]);

  const resetSession = async () => {
    await benchmarkHook.reset();
    setElapsed(0);
    onLogAdd('INFO', 'Accuracy session counters reset.');
  };

  const handleExportCSV = async () => {
    const csvContent = await benchmarkHook.exportCsv();
    downloadText(csvContent, `monorange_accuracy_report_${Date.now()}.csv`, 'text/csv');
    onLogAdd('INFO', 'Exported benchmark data stream to CSV format.');
  };

  const handleExportJSON = async () => {
    const dataStr = await benchmarkHook.exportJson();
    downloadText(dataStr, `monorange_accuracy_report_${Date.now()}.json`, 'application/json');
    onLogAdd('INFO', 'Exported benchmark data stream to JSON format.');
  };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Page header controls row */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-white/10 pb-4">
        <div>
          <h2 className="text-base font-serif italic text-white/90 tracking-wide font-normal">Accuracy Lab</h2>
          <p className="text-[11px] font-sans text-white/40 mt-0.5">Ground-truth geometric validation and frame error analytics.</p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            onClick={handleExportCSV}
            className="px-3 py-1.5 bg-transparent border border-white/10 text-[10px] font-mono uppercase tracking-wider text-white/90 rounded hover:border-[#C5A059] hover:text-[#C5A059] transition-all flex items-center gap-1.5"
          >
            <Download className="w-3.5 h-3.5 text-[#C5A059]" />
            <span>Export CSV</span>
          </button>
          
          <button
            onClick={handleExportJSON}
            className="px-3 py-1.5 bg-transparent border border-white/10 text-[10px] font-mono uppercase tracking-wider text-white/90 rounded hover:border-[#C5A059] hover:text-[#C5A059] transition-all flex items-center gap-1.5"
          >
            <Code className="w-3.5 h-3.5 text-[#C5A059]" />
            <span>Export JSON</span>
          </button>

          <button
            onClick={resetSession}
            className="px-3 py-1.5 bg-transparent border border-red-950/40 text-[10px] font-mono uppercase tracking-wider text-red-300 rounded hover:bg-red-950/20 hover:border-red-500/40 transition-colors flex items-center gap-1.5"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset Session</span>
          </button>
        </div>
      </div>

      {/* Main Grid: Left Setup + Right Results */}
      <div className="grid grid-cols-12 gap-6">
        
        {/* Benchmark setup side panel (Col Span 3) */}
        <div className="col-span-12 lg:col-span-3 flex flex-col gap-6">
          {/* Setup Panel */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col h-full shadow-md">
            <div className="text-[9px] font-mono font-semibold text-white/40 uppercase tracking-widest mb-4 border-b border-white/5 pb-2">
              BENCHMARK SETUP
            </div>

            <div className="space-y-4 flex-1">
              <div>
                <label className="block text-[10px] font-mono text-white/40 tracking-wider uppercase mb-1">GT Distance (m)</label>
                <input
                  type="number"
                  value={gtDistance}
                  onChange={(e) => setGtDistance(Number(e.target.value))}
                  step="0.05"
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
                />
              </div>

              <div>
                <label className="block text-[10px] font-mono text-white/40 tracking-wider uppercase mb-1">GT Lateral Offset (m)</label>
                <input
                  type="number"
                  value={gtLateralOffset}
                  onChange={(e) => setGtLateralOffset(Number(e.target.value))}
                  step="0.05"
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
                />
              </div>

              <div className="p-3 bg-[#050505] border border-white/10 rounded-lg flex justify-between items-center text-xs">
                <span className="text-white/50 text-[11px]">Calculated Angle</span>
                <span className="font-mono font-bold text-[#C5A059]">{calcAngle}°</span>
              </div>

              <div>
                <label className="block text-[10px] font-mono text-white/40 tracking-wider uppercase mb-1">Duration Window</label>
                <select
                  value={duration}
                  onChange={(e) => setDuration(Number(e.target.value))}
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs text-white/90 focus:border-[#C5A059] outline-none"
                >
                  <option value={30}>30 Seconds</option>
                  <option value={60}>1 Minute</option>
                  <option value={300}>5 Minutes</option>
                </select>
              </div>

              <div>
                <label className="block text-[10px] font-mono text-white/40 tracking-wider uppercase mb-1">Lighting Label</label>
                <input
                  value={lightingLabel}
                  onChange={(e) => setLightingLabel(e.target.value)}
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
                />
              </div>

              <div>
                <label className="block text-[10px] font-mono text-white/40 tracking-wider uppercase mb-1">Pose Label</label>
                <input
                  value={poseLabel}
                  onChange={(e) => setPoseLabel(e.target.value)}
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
                />
              </div>

              <div>
                <label className="block text-[10px] font-mono text-white/40 tracking-wider uppercase mb-1">Notes</label>
                <textarea
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  rows={2}
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none resize-none"
                />
              </div>

              <label className="flex items-start gap-2 text-[10px] text-white/50 leading-relaxed">
                <input
                  type="checkbox"
                  checked={simulationMode}
                  onChange={(e) => setSimulationMode(e.target.checked)}
                  className="mt-0.5 accent-[#C5A059]"
                />
                <span>
                  UI simulation mode only. It never records or exports real benchmark results.
                </span>
              </label>

              {isRunning && (
                <div className="bg-[#050505] p-3 rounded-lg border border-white/10 text-center">
                  <p className="text-[8px] text-white/40 font-mono tracking-widest uppercase">ELAPSED TIME</p>
                  <p className="text-sm font-mono font-bold text-[#C5A059] mt-1 animate-pulse">
                    {elapsed}s / {duration}s
                  </p>
                </div>
              )}
            </div>

            <button
              onClick={startBenchmark}
              disabled={isRunning}
              className={`w-full mt-6 py-2.5 rounded text-xs font-bold uppercase tracking-widest transition-all duration-300 flex justify-center items-center gap-1.5 ${
                isRunning
                  ? 'bg-[#C5A059]/10 text-[#C5A059]/60 border border-[#C5A059]/20 cursor-not-allowed animate-pulse'
                  : 'bg-[#C5A059] text-[#050505] hover:bg-[#D5B069] shadow-[0_2px_10px_rgba(197,160,89,0.2)]'
              }`}
            >
              <Play className="w-4 h-4 fill-current" />
              <span>{isRunning ? 'Stop Benchmark' : 'Start Benchmark'}</span>
            </button>
          </div>

          {/* Test Conditions Metadata Panel */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 shadow-md">
            <div className="text-[9px] font-mono font-semibold text-white/40 tracking-widest uppercase mb-3 border-b border-white/5 pb-2">
              ENVIRONMENT METADATA
            </div>
            <ul className="space-y-2 text-xs">
              <li className="flex justify-between items-center border-b border-white/5 pb-2">
                <span className="text-white/50">Lighting Label</span>
                <span className="font-mono font-semibold text-white/80">{lightingLabel || '--'}</span>
              </li>
              <li className="flex justify-between items-center border-b border-white/5 pb-2">
                <span className="text-white/50">Pose Label</span>
                <span className="font-mono font-semibold text-white/80">{poseLabel || '--'}</span>
              </li>
              <li className="flex justify-between items-center border-b border-white/5 pb-2">
                <span className="text-white/50">Distance Bounds</span>
                <span className="font-mono font-semibold text-white/80">
                  ±0.50m / ±1.00m
                </span>
              </li>
              <li className="flex justify-between items-center">
                <span className="text-white/50">Session State</span>
                <span className="font-mono font-semibold text-white/80">
                  {benchmarkHook.session?.state ?? 'idle'}
                </span>
              </li>
            </ul>
          </div>
        </div>

        {/* Analytics main column (Col Span 9) */}
        <div className="col-span-12 lg:col-span-9 flex flex-col gap-6">
          
          {/* Core Analytics Cards Grid */}
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
            {/* Metric Card: MAE Dist */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-3.5 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
              <span className="text-[8px] font-mono tracking-widest text-white/40 mb-1 z-10 uppercase">MAE (DIST)</span>
              <span className="text-base font-mono font-bold text-white/90 z-10">
                {benchmarkResult?.distance_mae_m?.toFixed(3) ?? '--'} m
              </span>
              <div className="absolute bottom-0 left-0 right-0 h-6 bg-gradient-to-t from-[#C5A059]/5 to-transparent z-0" />
            </div>

            {/* Metric Card: MAE Angle */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-3.5 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
              <span className="text-[8px] font-mono tracking-widest text-white/40 mb-1 z-10 uppercase">MAE (ANG)</span>
              <span className="text-base font-mono font-bold text-white/90 z-10">
                {benchmarkResult?.angle_mae_deg?.toFixed(1) ?? '--'}°
              </span>
              <div className="absolute bottom-0 left-0 right-0 h-6 bg-gradient-to-t from-[#C5A059]/5 to-transparent z-0" />
            </div>

            {/* Metric Card: 95th Percentile */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-3.5 flex flex-col relative overflow-hidden group hover:border-red-950/40 transition-colors duration-300 shadow-sm">
              <span className="text-[8px] font-mono tracking-widest text-white/40 mb-1 z-10 uppercase">95th %ILE</span>
              <span className="text-base font-mono font-bold text-red-300 z-10">
                {benchmarkHook.session?.summary.p95_absolute_distance_error_m?.toFixed(3) ?? '--'} m
              </span>
              <div className="absolute bottom-0 left-0 right-0 h-6 bg-gradient-to-t from-red-950/5 to-transparent z-0" />
            </div>

            {/* Metric Card: In Tolerance */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-3.5 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
              <span className="text-[8px] font-mono tracking-widest text-white/40 mb-1 z-10 uppercase">TOLERANCE RATE</span>
              <span className="text-base font-mono font-bold text-[#C5A059] z-10">
                {benchmarkHook.session?.summary.percent_within_0_50_m?.toFixed(0) ?? '--'}%
              </span>
              <div className="absolute bottom-0 left-0 right-0 h-6 bg-gradient-to-t from-[#C5A059]/5 to-transparent z-0" />
            </div>

            {/* Metric Card: Jitter RMS */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-3.5 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
              <span className="text-[8px] font-mono tracking-widest text-white/40 mb-1 z-10 uppercase">JITTER (RMS)</span>
              <span className="text-base font-mono font-bold text-white/90 z-10">
                {benchmarkHook.session?.summary.stationary_distance_jitter_m?.toFixed(3) ?? '--'} m
              </span>
              <div className="absolute bottom-0 left-0 right-0 h-6 bg-gradient-to-t from-[#C5A059]/5 to-transparent z-0" />
            </div>

            {/* Metric Card: Average FPS */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-3.5 flex flex-col relative overflow-hidden group hover:border-[#C5A059]/40 transition-colors duration-300 shadow-sm">
              <span className="text-[8px] font-mono tracking-widest text-white/40 mb-1 z-10 uppercase">AVERAGE FPS</span>
              <span className="text-base font-mono font-bold text-[#C5A059] z-10">
                {benchmarkResult?.avg_detector_fps?.toFixed(1) ?? '--'}
              </span>
              <div className="absolute bottom-0 left-0 right-0 h-6 bg-gradient-to-t from-[#C5A059]/5 to-transparent z-0" />
            </div>
          </div>

          {/* Visualizations row (Pred vs GT + Raw vs Filtered bars) */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 min-h-[250px]">
            {/* Chart 1: Pred vs Ground Truth */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col shadow-md">
              <div className="flex justify-between items-center mb-4 border-b border-white/5 pb-2">
                <div className="text-[10px] font-mono tracking-widest text-white/40 uppercase">Prediction Curve vs Ground Truth</div>
                <span className="text-[8px] font-mono px-2 py-0.5 bg-white/5 border border-white/10 rounded text-white/50 uppercase tracking-wider">Distance Plot</span>
              </div>

              {/* Graphical simulator block */}
              <div className="flex-1 bg-[#050505] border border-white/10 rounded-lg relative overflow-hidden flex items-center justify-center p-4">
                <div className="absolute left-0 right-0 h-[1px] bg-white/5 top-1/2" />
                <div className="absolute left-0 right-0 h-[1px] border-t border-dashed border-[#C5A059]/10 top-[40%]" />
                <div className="absolute left-0 right-0 h-[1px] border-t border-dashed border-[#C5A059]/10 top-[60%]" />
                
                {chartSamples.length === 0 ? (
                  <span className="text-xs text-white/30">No real benchmark samples yet.</span>
                ) : (
                  <svg className="absolute inset-0 w-full h-full" preserveAspectRatio="none" viewBox="0 0 500 100">
                    <polyline fill="none" stroke="rgba(255,255,255,0.16)" strokeWidth="1" points={rawDistancePoints} />
                    <polyline fill="none" stroke="#C5A059" strokeWidth="1.5" points={distancePoints} />
                    <line x1="0" y1="50" x2="500" y2="50" stroke="rgba(255, 255, 255, 0.35)" strokeWidth="1" strokeDasharray="3 3" />
                  </svg>
                )}
                
                <span className="absolute bottom-2 right-2 text-[8px] font-mono text-white/35 uppercase tracking-wider">Time (s) ➔</span>
              </div>
            </div>

            {/* Chart 2: Raw vs Filtered Error */}
            <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col shadow-md">
              <div className="flex justify-between items-center mb-4 border-b border-white/5 pb-2">
                <div className="text-[10px] font-mono tracking-widest text-white/40 uppercase">Noise Filter Diagnostics</div>
                <div className="flex gap-2">
                  <span className="flex items-center gap-1 text-[8px] font-mono text-white/40 uppercase tracking-widest">
                    <span className="w-1.5 h-1.5 bg-white/10 rounded-full" /> Raw
                  </span>
                  <span className="flex items-center gap-1 text-[8px] font-mono text-white/40 uppercase tracking-widest">
                    <span className="w-1.5 h-1.5 bg-[#C5A059] rounded-full" /> Filtered
                  </span>
                </div>
              </div>

              {/* Graphic container with responsive bars */}
              <div className="flex-1 bg-[#050505] border border-white/10 rounded-lg relative overflow-hidden flex items-end justify-around p-4 h-full">
                <div className="absolute left-0 right-0 h-[1px] bg-white/5 top-1/2" />
                
                {rawFilteredPairs.length === 0 ? (
                  <span className="self-center text-xs text-white/30">No raw or filtered samples recorded.</span>
                ) : (
                  rawFilteredPairs.map((sample, index) => (
                    <div key={`${sample.timestamp}-${index}`} className="w-1 bg-white/10 relative rounded-sm" style={{ height: `${barHeight(sample.raw_distance_m, gtDistance)}%` }}>
                      <div className="absolute bottom-0 left-0 right-0 bg-[#C5A059] rounded-sm" style={{ height: `${barHeight(sample.filtered_distance_m, gtDistance)}%` }} />
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          {/* Data stream log table (Real-time update) */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl overflow-hidden flex flex-col h-[230px] shadow-md">
            <div className="px-4 py-2 border-b border-white/10 bg-[#0A0A0A] flex justify-between items-center">
              <div className="text-[10px] font-mono font-semibold text-white/50 uppercase tracking-widest">
                Data Stream Frame Buffer
              </div>
              <span className="text-[8px] font-mono text-[#C5A059] px-2 py-0.5 border border-[#C5A059]/30 rounded animate-pulse uppercase tracking-wider font-bold bg-[#C5A059]/5">
                {isRunning ? 'STREAMING' : 'IDLE'}
              </span>
            </div>

            <div className="overflow-y-auto flex-1 bg-[#050505]">
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 bg-[#050505] border-b border-white/10 z-10 text-[8px] font-mono text-white/40 uppercase tracking-widest">
                  <tr>
                    <th className="px-4 py-2.5 w-[25%]">Timestamp</th>
                    <th className="px-4 py-2.5 w-[25%]">Raw Dist (m)</th>
                    <th className="px-4 py-2.5 w-[25%]">Filtered Dist (m)</th>
                    <th className="px-4 py-2.5 w-[25%]">Error / Delta</th>
                  </tr>
                </thead>
                <tbody className="text-xs font-mono text-white/70">
                  {streamLog.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="px-4 py-12 text-center text-white/30 italic font-sans text-xs">
                        No telemetry frames benchmarked yet. Click Start Benchmark.
                      </td>
                    </tr>
                  ) : (
                    streamLog.map((row) => (
                      <tr key={row.id} className="border-b border-white/5 hover:bg-white/5 transition-colors">
                        <td className="px-4 py-1.5 text-white/40">{row.timestamp}</td>
                        <td className="px-4 py-1.5 text-white/60">{row.rawDist?.toFixed(3) ?? '--'}</td>
                        <td className="px-4 py-1.5 text-[#C5A059] font-bold">{row.filteredDist?.toFixed(3) ?? '--'}</td>
                        <td className="px-4 py-1.5">
                          <span className={row.error === null || row.error >= 0 ? 'text-[#C5A059]' : 'text-red-400'}>
                            {formatSigned(row.error)}
                          </span>
                          <span className="text-white/20 mx-1.5">/</span>
                          <span className="text-white/30">
                            {formatSigned(row.delta)}
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

        </div>
      </div>
    </div>
  );
};

function downloadText(content: string, filename: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function buildDistancePolyline(values: Array<number | null>, groundTruth: number): string {
  const usable = values.flatMap((value, index) => (value === null ? [] : [{ value, index }]));
  if (usable.length === 0) return '';
  const scale = Math.max(0.5, ...usable.map(({ value }) => Math.abs(value - groundTruth))) * 2;
  return usable
    .map(({ value, index }) => {
      const x = values.length === 1 ? 0 : (index / (values.length - 1)) * 500;
      const y = 50 - ((value - groundTruth) / scale) * 100;
      return `${x.toFixed(1)},${Math.max(0, Math.min(100, y)).toFixed(1)}`;
    })
    .join(' ');
}

function barHeight(value: number | null, groundTruth: number): number {
  if (value === null) return 0;
  return Math.max(5, Math.min(95, Math.abs(value - groundTruth) * 90 + 8));
}

function formatSigned(value: number | null): string {
  if (value === null) return '--';
  return value >= 0 ? `+${value.toFixed(3)}` : value.toFixed(3);
}
