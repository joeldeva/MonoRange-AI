/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React from 'react';
import { EstimationSettings } from '../types';
import { Video, Monitor, Cpu, ShieldAlert, Sliders } from 'lucide-react';
import { useSettings } from '../hooks';

interface SettingsPanelProps {
  settings: EstimationSettings;
  setSettings: React.Dispatch<React.SetStateAction<EstimationSettings>>;
  runtimeSettingsHook: ReturnType<typeof useSettings>;
  onLogAdd: (level: 'INFO' | 'WARN' | 'ERROR', message: string) => void;
}

export const SettingsPanel: React.FC<SettingsPanelProps> = ({
  settings,
  setSettings,
  runtimeSettingsHook,
  onLogAdd,
}) => {
  const handleToggle = (key: keyof EstimationSettings) => {
    setSettings((prev) => {
      const nextValue = !prev[key];
      onLogAdd('INFO', `Setting toggle changed: ${String(key)}=${nextValue}`);
      return { ...prev, [key]: nextValue };
    });
  };

  const handleYawCorrectionToggle = () => {
    const current = runtimeSettingsHook.settings?.yaw_correction_enabled ?? settings.enableYawPitchComp;
    void runtimeSettingsHook.patch({ yaw_correction_enabled: !current }).then((patched) => {
      if (patched) {
        setSettings((prev) => ({ ...prev, enableYawPitchComp: patched.yaw_correction_enabled }));
        onLogAdd('INFO', `Backend yaw correction ${patched.yaw_correction_enabled ? 'enabled' : 'disabled'}.`);
      } else {
        onLogAdd('ERROR', runtimeSettingsHook.error ?? 'Backend yaw correction update failed.');
      }
    });
  };

  const handleNumericChange = (key: keyof EstimationSettings, val: number) => {
    setSettings((prev) => {
      onLogAdd('INFO', `Parameter value changed: ${String(key)}=${val}`);
      return { ...prev, [key]: val };
    });
  };

  const handleSelectChange = (key: keyof EstimationSettings, val: string) => {
    setSettings((prev) => {
      onLogAdd('INFO', `Dropdown theme value changed: ${String(key)}=${val}`);
      return { ...prev, [key]: val };
    });
  };

  const handleDeleteLocalData = () => {
    const confirmDelete = window.confirm("Are you sure you want to permanently erase all local calibration profiles and cached benchmark frames? This cannot be undone.");
    if (confirmDelete) {
      localStorage.clear();
      onLogAdd('WARN', 'Purged local browser cache records. Default parameters reinstated.');
      alert("Local cached data has been permanently cleared.");
    }
  };

  return (
    <div className="space-y-6 animate-fade-in">
      
      {/* Bento Layout Grid */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-6">
        
        {/* Left Column: Camera and Display (Span 4) */}
        <div className="md:col-span-4 flex flex-col gap-6">
          
          {/* Camera Card */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 relative overflow-hidden group shadow-md">
            <div className="absolute top-0 left-0 w-1 h-full bg-white/10 group-hover:bg-[#C5A059] transition-all duration-300" />
            <h3 className="text-xs font-serif italic text-white/95 uppercase tracking-[0.15em] font-normal mb-4 flex items-center gap-2">
              <Video className="w-4 h-4 text-[#C5A059]" />
              <span>Camera Settings</span>
            </h3>

            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-white/60">Lens Undistortion</span>
                <button
                  onClick={() => handleToggle('lensUndistortion')}
                  className="text-xs font-mono font-bold tracking-widest uppercase transition-colors"
                >
                  <span className={`px-2 py-0.5 rounded border text-[9px] ${
                    settings.lensUndistortion
                      ? 'border-[#C5A059] text-[#C5A059] bg-[#C5A059]/5'
                      : 'border-white/10 text-white/30'
                  }`}>
                    {settings.lensUndistortion ? 'Active' : 'Bypassed'}
                  </span>
                </button>
              </div>

              <div className="flex flex-col gap-1.5">
                <label className="block text-[10px] font-mono tracking-widest text-white/40 uppercase">Frame Intervals (ms)</label>
                <input
                  type="number"
                  value={settings.frameIntervals}
                  onChange={(e) => handleNumericChange('frameIntervals', Number(e.target.value))}
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
                />
              </div>
            </div>
          </div>

          {/* Display Card */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 relative overflow-hidden group shadow-md">
            <div className="absolute top-0 left-0 w-1 h-full bg-white/10 group-hover:bg-[#C5A059] transition-all duration-300" />
            <h3 className="text-xs font-serif italic text-white/95 uppercase tracking-[0.15em] font-normal mb-4 flex items-center gap-2">
              <Monitor className="w-4 h-4 text-[#C5A059]" />
              <span>Display Layout</span>
            </h3>

            <div className="space-y-4">
              <div className="flex flex-col gap-1.5">
                <label className="text-[10px] font-mono tracking-widest text-white/40 uppercase">Overlay Theme</label>
                <select
                  value={settings.overlayTheme}
                  onChange={(e) => handleSelectChange('overlayTheme', e.target.value)}
                  className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs text-white/90 focus:border-[#C5A059] outline-none"
                >
                  <option>High Contrast (Sky)</option>
                  <option>Status Driven (Emerald/Amber)</option>
                  <option>Monochrome</option>
                </select>
              </div>

              <div className="flex items-center justify-between">
                <span className="text-xs text-white/60">Show Crosshairs</span>
                <button
                  onClick={() => handleToggle('showCrosshairs')}
                  className="text-xs font-mono font-bold tracking-widest uppercase transition-colors"
                >
                  <span className={`px-2 py-0.5 rounded border text-[9px] ${
                    settings.showCrosshairs
                      ? 'border-[#C5A059] text-[#C5A059] bg-[#C5A059]/5'
                      : 'border-white/10 text-white/30'
                  }`}>
                    {settings.showCrosshairs ? 'Visible' : 'Hidden'}
                  </span>
                </button>
              </div>
            </div>
          </div>

        </div>

        {/* Right Column: Engine Threshold Parameters (Span 8) */}
        <div className="md:col-span-8 flex flex-col gap-6">
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-6 relative overflow-hidden group h-full shadow-md">
            <div className="absolute top-0 left-0 w-1 h-full bg-white/10 group-hover:bg-[#C5A059] transition-all duration-300" />
            
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 h-full">
              {/* Detection Core */}
              <div className="space-y-5">
                <h3 className="text-xs font-serif italic text-white/95 uppercase tracking-[0.15em] font-normal flex items-center gap-2 border-b border-white/5 pb-2">
                  <Cpu className="w-4 h-4 text-[#C5A059]" />
                  <span>Detection Engine</span>
                </h3>

                <div className="space-y-4">
                  <div>
                    <div className="flex justify-between items-center mb-1.5">
                      <span className="text-xs text-white/60">Confidence Threshold</span>
                      <span className="text-xs font-mono font-bold text-[#C5A059]">{settings.confidenceThreshold.toFixed(2)}</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="1"
                      step="0.05"
                      value={settings.confidenceThreshold}
                      onChange={(e) => handleNumericChange('confidenceThreshold', Number(e.target.value))}
                      className="w-full accent-[#C5A059]"
                    />
                  </div>

                  <div className="flex flex-col gap-1.5">
                    <label className="block text-[10px] font-mono tracking-widest text-white/40 uppercase">Face Width Assumption (mm)</label>
                    <input
                      type="number"
                      value={settings.faceWidthAssumption}
                      onChange={(e) => handleNumericChange('faceWidthAssumption', Number(e.target.value))}
                      className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
                    />
                    <p className="text-[10px] text-white/30 font-sans leading-relaxed">
                      Standard human inter-pupillary / zygomatic baseline for monocular depth algorithms.
                    </p>
                  </div>
                </div>
              </div>

              {/* Filtering Temporal Core */}
              <div className="space-y-5">
                <h3 className="text-xs font-serif italic text-white/95 uppercase tracking-[0.15em] font-normal flex items-center gap-2 border-b border-white/5 pb-2">
                  <Sliders className="w-4 h-4 text-[#C5A059]" />
                  <span>Temporal Filtering</span>
                </h3>

                <div className="space-y-4">
                  <div>
                    <div className="flex justify-between items-center mb-1.5">
                      <span className="text-xs text-white/60">EMA Alpha (Smoothing)</span>
                      <span className="text-xs font-mono font-bold text-[#C5A059]">{settings.emaAlpha.toFixed(2)}</span>
                    </div>
                    <input
                      type="range"
                      min="0"
                      max="1"
                      step="0.05"
                      value={settings.emaAlpha}
                      onChange={(e) => handleNumericChange('emaAlpha', Number(e.target.value))}
                      className="w-full accent-[#C5A059]"
                    />
                  </div>

                  <div className="flex flex-col gap-1.5">
                    <label className="block text-[10px] font-mono tracking-widest text-white/40 uppercase">Outlier Threshold (Z-Score)</label>
                    <input
                      type="number"
                      step="0.1"
                      value={settings.outlierThreshold}
                      onChange={(e) => handleNumericChange('outlierThreshold', Number(e.target.value))}
                      className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
                    />
                    <p className="text-[10px] text-white/30 font-sans leading-relaxed">
                      Sigma multiplier used for real-time statistical anomaly rejection.
                    </p>
                  </div>
                </div>
              </div>

            </div>
          </div>
        </div>

      </div>

      {/* Row 3: Limits & Pose Correction Settings */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        
        {/* Distance limits */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 relative overflow-hidden group shadow-md">
          <div className="absolute top-0 left-0 w-1 h-full bg-white/10 group-hover:bg-[#C5A059] transition-all duration-300" />
          <h3 className="text-xs font-serif italic text-white/95 uppercase tracking-[0.15em] font-normal mb-4">Distance Limits</h3>
          <div className="flex flex-col gap-1.5">
            <label className="block text-[10px] font-mono tracking-widest text-white/40 uppercase">Max Reliable Distance (m)</label>
            <input
              type="number"
              step="0.5"
              value={settings.maxReliableDistance}
              onChange={(e) => handleNumericChange('maxReliableDistance', Number(e.target.value))}
              className="w-full bg-[#050505] border border-white/10 rounded p-2.5 text-xs font-mono text-white/90 focus:border-[#C5A059] outline-none"
            />
          </div>
        </div>

        {/* Pose correction */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 relative overflow-hidden group shadow-md">
          <div className="absolute top-0 left-0 w-1 h-full bg-white/10 group-hover:bg-[#C5A059] transition-all duration-300" />
          <h3 className="text-xs font-serif italic text-white/95 uppercase tracking-[0.15em] font-normal mb-4">Pose Correction</h3>
          <div className="flex items-center justify-between h-[34px]">
            <span className="text-xs text-white/60">Enable Yaw/Pitch Comp.</span>
            <button
              onClick={handleYawCorrectionToggle}
              className="text-xs font-mono font-bold tracking-widest uppercase transition-colors"
            >
              <span className={`px-2 py-0.5 rounded border text-[9px] ${
                (runtimeSettingsHook.settings?.yaw_correction_enabled ?? settings.enableYawPitchComp)
                  ? 'border-[#C5A059] text-[#C5A059] bg-[#C5A059]/5'
                  : 'border-white/10 text-white/30'
              }`}>
                {(runtimeSettingsHook.settings?.yaw_correction_enabled ?? settings.enableYawPitchComp) ? 'Active' : 'Disabled'}
              </span>
            </button>
          </div>
        </div>

        {/* Adaptive Perf */}
        <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 relative overflow-hidden group shadow-md">
          <div className="absolute top-0 left-0 w-1 h-full bg-white/10 group-hover:bg-[#C5A059] transition-all duration-300" />
          <h3 className="text-xs font-serif italic text-white/95 uppercase tracking-[0.15em] font-normal mb-4">Adaptive Perf.</h3>
          <div className="flex items-center justify-between h-[34px]">
            <span className="text-xs text-white/60">Auto-Drop Frames</span>
            <button
              onClick={() => handleToggle('autoDropFrames')}
              className="text-xs font-mono font-bold tracking-widest uppercase transition-colors"
            >
              <span className={`px-2 py-0.5 rounded border text-[9px] ${
                settings.autoDropFrames
                  ? 'border-[#C5A059] text-[#C5A059] bg-[#C5A059]/5'
                  : 'border-white/10 text-white/30'
              }`}>
                {settings.autoDropFrames ? 'Enabled' : 'Disabled'}
              </span>
            </button>
          </div>
        </div>

      </div>

      {/* Danger Zone */}
      <div className="bg-red-950/15 border border-red-900/40 rounded-xl p-6 relative overflow-hidden shadow-md">
        <div className="absolute top-0 left-0 w-1 h-full bg-red-600" />
        
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <h3 className="text-xs font-serif italic text-red-300 uppercase tracking-[0.15em] font-normal flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-red-400" />
              <span>Danger Zone</span>
            </h3>
            <p className="text-xs text-white/50 mt-1 leading-relaxed">
              Permanently erase all local calibration profiles and cached benchmark frames. This action cannot be reverted.
            </p>
          </div>

          <button
            onClick={handleDeleteLocalData}
            className="px-4 py-2.5 bg-transparent border border-red-500/35 text-[10px] font-mono tracking-wider uppercase text-red-300 rounded hover:bg-red-950/30 hover:border-red-400 transition-all whitespace-nowrap"
          >
            Delete Local Data
          </button>
        </div>
      </div>

    </div>
  );
};
