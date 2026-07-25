/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useState, useEffect, useRef } from 'react';
import { LogEntry } from '../types';
import { Terminal } from 'lucide-react';
import { BackendMetrics } from '../api';

interface PerformanceTelemetryProps {
  logs: LogEntry[];
  backendMetrics: BackendMetrics;
  onLogAdd: (level: 'INFO' | 'WARN' | 'ERROR', message: string) => void;
  onLogsClear: () => void;
}

export const PerformanceTelemetry: React.FC<PerformanceTelemetryProps> = ({
  logs,
  backendMetrics,
  onLogAdd,
  onLogsClear,
}) => {
  const terminalEndRef = useRef<HTMLDivElement>(null);
  const [activeMode, setActiveMode] = useState<string>(backendMetrics.mode);
  const cameraFps = backendMetrics.capture_fps;
  const detectorFps = backendMetrics.detector_fps;
  const latency = backendMetrics.latency_ms;
  const cpuPercent = backendMetrics.cpu_percent;
  const memoryMb = backendMetrics.memory_rss_mb;
  const scheduler = backendMetrics.scheduler;
  const schedulerParameters = scheduler.parameters;

  // Scroll to bottom of system logs on change
  useEffect(() => {
    terminalEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [logs]);

  useEffect(() => {
    setActiveMode(backendMetrics.mode);
  }, [backendMetrics.mode]);

  const selectMode = (mode: string) => {
    setActiveMode(mode);
    onLogAdd('INFO', `Selected mode in UI: targetMode=${mode}. Apply from Live Estimation controls to update backend config.`);
  };

  const handleClearLogs = () => {
    onLogsClear();
    onLogAdd('INFO', 'System audit logger registers purged.');
  };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Real-time Stats row */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Camera FPS card */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col gap-2 shadow-sm relative overflow-hidden">
          <span className="text-[9px] font-mono tracking-wider text-white/40 uppercase">Camera Frame Rate</span>
          <span className="text-xl font-mono font-bold text-white/95">{cameraFps}</span>
          
          {/* Sparkline Bar Representation */}
          <div className="h-8 flex items-end gap-1.5 mt-2">
            <div className="bg-[#C5A059] w-full rounded-t-sm" style={{ height: '90%' }} />
            <div className="bg-[#C5A059] w-full rounded-t-sm" style={{ height: '95%' }} />
            <div className="bg-[#C5A059] w-full rounded-t-sm" style={{ height: '85%' }} />
            <div className="bg-[#C5A059] w-full rounded-t-sm" style={{ height: '92%' }} />
            <div className="bg-[#C5A059] w-full rounded-t-sm" style={{ height: '98%' }} />
            <div className="bg-[#C5A059] w-full rounded-t-sm" style={{ height: '90%' }} />
            <div className="bg-[#C5A059] w-full rounded-t-sm" style={{ height: '100%' }} />
          </div>
        </div>

        {/* Detector FPS card */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col gap-2 shadow-sm relative overflow-hidden">
          <span className="text-[9px] font-mono tracking-wider text-white/40 uppercase">Detector Frame Rate</span>
          <span className="text-xl font-mono font-bold text-white/95">{detectorFps}</span>
          
          {/* Sparkline Bar Representation */}
          <div className="h-8 flex items-end gap-1.5 mt-2">
            <div className="bg-[#C5A059]/60 w-full rounded-t-sm" style={{ height: activeMode === 'Fast' ? '92%' : '60%' }} />
            <div className="bg-[#C5A059]/60 w-full rounded-t-sm" style={{ height: activeMode === 'Fast' ? '88%' : '65%' }} />
            <div className="bg-[#C5A059]/60 w-full rounded-t-sm" style={{ height: activeMode === 'Fast' ? '94%' : '55%' }} />
            <div className="bg-[#C5A059]/60 w-full rounded-t-sm" style={{ height: activeMode === 'Fast' ? '90%' : '62%' }} />
            <div className="bg-[#C5A059]/60 w-full rounded-t-sm" style={{ height: activeMode === 'Fast' ? '85%' : '58%' }} />
            <div className="bg-[#C5A059]/60 w-full rounded-t-sm" style={{ height: activeMode === 'Fast' ? '91%' : '60%' }} />
            <div className="bg-[#C5A059]/60 w-full rounded-t-sm" style={{ height: activeMode === 'Fast' ? '95%' : '64%' }} />
          </div>
        </div>

        {/* Latency card */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col gap-2 shadow-sm relative overflow-hidden">
          <span className="text-[9px] font-mono tracking-wider text-white/40 uppercase">Processing Latency</span>
          <div className="flex items-baseline gap-1">
            <span className="text-xl font-mono font-bold text-[#C5A059]">{latency}</span>
            <span className="text-[10px] font-mono text-white/40">ms</span>
          </div>
          
          {/* Sparkline bar */}
          <div className="h-8 flex items-end gap-1.5 mt-2">
            <div className="bg-[#C5A059]/40 w-full rounded-t-sm" style={{ height: '30%' }} />
            <div className="bg-[#C5A059]/40 w-full rounded-t-sm" style={{ height: '25%' }} />
            <div className="bg-[#C5A059]/40 w-full rounded-t-sm" style={{ height: '35%' }} />
            <div className="bg-[#C5A059]/40 w-full rounded-t-sm" style={{ height: '28%' }} />
            <div className="bg-[#C5A059]/40 w-full rounded-t-sm" style={{ height: '32%' }} />
            <div className="bg-[#C5A059]/40 w-full rounded-t-sm" style={{ height: '20%' }} />
            <div className="bg-[#C5A059]/40 w-full rounded-t-sm" style={{ height: '30%' }} />
          </div>
        </div>

        {/* CPU / Memory card */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-4 flex flex-col gap-2 shadow-sm">
          <span className="text-[9px] font-mono tracking-wider text-white/40 uppercase">Resource Load</span>
          
          <div className="flex flex-col gap-1.5 mt-1.5">
            {/* CPU */}
            <div className="flex justify-between items-center text-[11px]">
              <span className="font-mono text-white/50">CPU Usage</span>
              <span className="font-mono font-bold text-white/95">
                {cpuPercent === null ? '--' : `${cpuPercent.toFixed(1)}%`}
              </span>
            </div>
            <div className="w-full bg-white/5 h-1 rounded-full overflow-hidden">
              <div className="bg-[#C5A059] h-full transition-all duration-500" style={{ width: `${Math.min(100, cpuPercent ?? 0)}%` }} />
            </div>

            {/* RAM */}
            <div className="flex justify-between items-center text-[11px] mt-1">
              <span className="font-mono text-white/50">RAM Usage</span>
              <span className="font-mono font-bold text-white/95">
                {memoryMb === null ? '--' : `${memoryMb.toFixed(0)} MB`}
              </span>
            </div>
            <div className="w-full bg-white/5 h-1 rounded-full overflow-hidden">
              <div className="bg-[#C5A059]/75 h-full transition-all duration-500" style={{ width: `${Math.min(100, (memoryMb ?? 0) / 10)}%` }} />
            </div>
          </div>
        </div>
      </section>

      <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 shadow-md">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-3">
          <div>
            <h3 className="text-xs font-serif italic text-[#C5A059] uppercase tracking-[0.2em] font-normal">
              Adaptive Scheduler Debug
            </h3>
            <p className="mt-1 text-[9px] font-mono uppercase tracking-wider text-white/35">
              {scheduler.enabled ? `Active / ${scheduler.policy}` : `${backendMetrics.mode} / bypassed`}
            </p>
          </div>
          <span className={`border px-2 py-1 text-[8px] font-mono uppercase tracking-wider ${
            scheduler.enabled
              ? 'border-[#C5A059]/60 bg-[#C5A059]/5 text-[#C5A059]'
              : 'border-white/10 text-white/35'
          }`}>
            {scheduler.enabled ? 'Adaptive' : 'Fixed mode'}
          </span>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-px overflow-hidden border border-white/10 bg-white/10 sm:grid-cols-3 lg:grid-cols-5">
          {[
            ['Detector interval', `${schedulerParameters.detector_frame_interval} frame${schedulerParameters.detector_frame_interval === 1 ? '' : 's'}`],
            ['Landmark interval', `${schedulerParameters.landmark_frame_interval} frames`],
            ['Annotation rate', `${schedulerParameters.annotation_fps.toFixed(1)} Hz`],
            ['Metric publish', `${schedulerParameters.metric_publish_hz.toFixed(1)} Hz`],
            ['JPEG quality', String(schedulerParameters.jpeg_quality)],
          ].map(([label, value]) => (
            <div key={label} className="min-w-0 bg-[#080808] px-3 py-3">
              <div className="truncate text-[8px] font-mono uppercase tracking-wider text-white/35">{label}</div>
              <div className="mt-1 truncate text-xs font-mono font-semibold text-white/85">{value}</div>
            </div>
          ))}
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-[minmax(0,0.8fr)_minmax(0,2fr)_auto] md:items-start">
          <div className="min-w-0">
            <div className="text-[8px] font-mono uppercase tracking-wider text-white/35">Last decision</div>
            <div className="mt-1 break-words text-[11px] font-mono text-white/80">
              {scheduler.last_decision.replaceAll('_', ' ')}
            </div>
          </div>
          <div className="min-w-0">
            <div className="text-[8px] font-mono uppercase tracking-wider text-white/35">Reason</div>
            <div className="mt-1 text-[11px] leading-relaxed text-white/60">{scheduler.reason}</div>
          </div>
          <div className="min-w-[110px] md:text-right">
            <div className="text-[8px] font-mono uppercase tracking-wider text-white/35">Since change</div>
            <div className="mt-1 text-[11px] font-mono text-[#C5A059]">
              {scheduler.time_since_last_change_s.toFixed(1)} s
            </div>
          </div>
        </div>
      </section>

      {/* Main Layout split: charts and terminal */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        
        {/* Left/Center Columns: comparison metrics & Latency Chart */}
        <div className="lg:col-span-2 flex flex-col gap-6">
          {/* Latency Chart */}
          <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col shadow-md h-80">
            <div className="flex justify-between items-center mb-4 border-b border-white/5 pb-2">
              <h3 className="text-xs font-serif italic text-[#C5A059] uppercase tracking-[0.2em] font-normal">Throughput vs Latency</h3>
              <div className="flex gap-4">
                <span className="inline-flex items-center gap-1.5 text-[8px] font-mono text-[#C5A059] tracking-widest uppercase">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#C5A059]" /> Frame Rate
                </span>
                <span className="inline-flex items-center gap-1.5 text-[8px] font-mono text-white/30 tracking-widest uppercase">
                  <span className="w-1.5 h-1.5 rounded-full bg-white/30" /> Latency (ms)
                </span>
              </div>
            </div>

            <div className="flex-1 relative border-l border-b border-white/10 ml-6 mb-2">
              <div className="absolute inset-0 flex flex-col justify-between border-t border-white/5">
                <div className="border-b border-white/5 flex-1" />
                <div className="border-b border-white/5 flex-1" />
                <div className="border-b border-white/5 flex-1" />
              </div>

              {/* Vector curves representing CPU load and through latency */}
              <svg className="absolute inset-0 w-full h-full" preserveAspectRatio="none">
                <polyline
                  fill="none"
                  stroke="#C5A059"
                  strokeWidth="2"
                  points="0,150 50,140 100,145 150,130 200,120 250,135 300,110 350,115 400,90 450,100 500,80"
                />
                <polyline
                  fill="none"
                  stroke="rgba(255, 255, 255, 0.2)"
                  strokeDasharray="4"
                  strokeWidth="1.5"
                  points="0,50 50,55 100,45 150,60 200,65 250,50 300,75 350,70 400,85 450,80 500,100"
                />
              </svg>
            </div>
          </section>

          {/* Mode comparison table */}
          <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 shadow-md">
            <h3 className="text-xs font-serif italic text-[#C5A059] border-b border-white/10 pb-2 uppercase tracking-[0.2em] font-normal mb-4">
              Execution Mode Profiling
            </h3>
            
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-white/10 text-[8px] font-mono text-white/40 uppercase tracking-widest">
                    <th className="py-2.5 px-3">Profiling Model</th>
                    <th className="py-2.5 px-3 text-right">Throughput</th>
                    <th className="py-2.5 px-3 text-right">P99 Latency</th>
                    <th className="py-2.5 px-3 text-center">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    { id: 'Fast', fps: '60.2 FPS', lat: '8.4 ms' },
                    { id: 'Balanced', fps: '30.1 FPS', lat: '16.8 ms' },
                    { id: 'Accurate', fps: '15.5 FPS', lat: '32.1 ms' },
                    { id: 'Adaptive', fps: 'Variable', lat: 'Variable' },
                  ].map((mode) => {
                    const isActive = activeMode === mode.id;
                    return (
                      <tr
                        key={mode.id}
                        onClick={() => selectMode(mode.id)}
                        className={`border-b border-white/5 hover:bg-white/5 transition-all cursor-pointer ${
                          isActive ? 'bg-[#C5A059]/5' : ''
                        }`}
                      >
                        <td className={`py-3 px-3 font-semibold ${isActive ? 'text-[#C5A059]' : 'text-white/70'}`}>
                          {mode.id}
                        </td>
                        <td className="py-3 px-3 text-right font-mono text-white/50">{mode.fps}</td>
                        <td className="py-3 px-3 text-right font-mono text-white/50">{mode.lat}</td>
                        <td className="py-3 px-3 text-center">
                          <span className={`inline-flex items-center px-2 py-0.5 rounded text-[8px] font-mono uppercase tracking-wider border ${
                            isActive
                              ? 'border-[#C5A059] text-[#C5A059] bg-[#C5A059]/5'
                              : 'border-white/10 text-white/30'
                          }`}>
                            {isActive ? 'Active' : 'Idle'}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>

        {/* Right Column: Interactive Audit terminal (Logs) */}
        <div className="lg:col-span-1 flex flex-col">
          <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col h-full min-h-[420px] shadow-md">
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-xs font-serif italic text-[#C5A059] flex items-center gap-1.5 uppercase tracking-[0.15em] font-normal">
                <Terminal className="w-4 h-4 text-[#C5A059]" />
                <span>System Logs</span>
              </h3>
              <button
                onClick={handleClearLogs}
                className="text-[9px] font-mono text-[#C5A059] hover:text-white transition-colors uppercase tracking-wider"
              >
                Clear
              </button>
            </div>

            {/* Terminal screen overlay */}
            <div className="flex-1 bg-[#050505] border border-white/10 rounded-lg p-3 overflow-y-auto text-[10px] font-mono text-white/45 flex flex-col gap-1.5 h-72">
              {logs.map((entry) => {
                let badgeColor = 'text-[#C5A059]/80';
                if (entry.level === 'WARN') badgeColor = 'text-amber-500';
                if (entry.level === 'ERROR') badgeColor = 'text-red-400';

                return (
                  <div key={entry.id} className="flex gap-2 items-start leading-relaxed">
                    <span className={`${badgeColor} font-bold shrink-0 uppercase tracking-wide`}>[{entry.level}]</span>
                    <span className="text-white/60">{entry.timestamp} {entry.message}</span>
                  </div>
                );
              })}
              
              {/* Pulsing blinking visual terminal cursor */}
              <div className="flex items-center mt-1">
                <div className="w-1.5 h-3.5 bg-[#C5A059] animate-pulse" />
              </div>

              {/* Scroll anchor */}
              <div ref={terminalEndRef} />
            </div>
          </section>
        </div>

      </div>
    </div>
  );
};
