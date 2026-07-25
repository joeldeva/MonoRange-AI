/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useState } from 'react';
import { CameraViewport } from './CameraViewport';
import { EstimationSettings } from '../types';
import { Check } from 'lucide-react';
import { BackendMetrics } from '../api';
import { useCalibration, useCameraStatus } from '../hooks';
import {
  backendCameraIndex,
  CameraInput,
  deviceFacingMode,
  useDeviceCamera,
} from '../deviceCamera';

interface CalibrationProps {
  settings: EstimationSettings;
  backendMetrics: BackendMetrics;
  calibrationHook: ReturnType<typeof useCalibration>;
  cameraHook: ReturnType<typeof useCameraStatus>;
  deviceCameraHook: ReturnType<typeof useDeviceCamera>;
  onLogAdd: (level: 'INFO' | 'WARN' | 'ERROR', message: string) => void;
}

export const Calibration: React.FC<CalibrationProps> = ({
  settings,
  backendMetrics,
  calibrationHook,
  cameraHook,
  deviceCameraHook,
  onLogAdd,
}) => {
  const [cameraDevice, setCameraDevice] = useState<CameraInput>('device:user');
  const [resolution, setResolution] = useState<string>('640x480@30');
  const [faceWidth, setFaceWidth] = useState<number>(14.5);
  const [refDist, setRefDist] = useState<number>(60.0);
  const [profileName, setProfileName] = useState<string>('Desk Setup 1');
  const [profileType, setProfileType] = useState<'personalised' | 'generic'>('personalised');

  // Interactive Calibration States
  const isCalibrating = calibrationHook.status?.state === 'collecting';
  const samplesCount = calibrationHook.status?.accepted_samples ?? 0;
  const rejectedCount = calibrationHook.status?.rejected_samples ?? 0;
  const requiredSamples = calibrationHook.status?.required_valid_samples ?? 60;
  const lastProfile = calibrationHook.completeResult?.profile ?? calibrationHook.profiles[0] ?? null;
  const computedFocal = lastProfile?.focal_length_px ?? null;
  const computedStdDev = lastProfile?.face_width_stddev_px ?? null;
  const computedScore = lastProfile?.quality_score ?? null;
  const lastRunText = calibrationHook.completeResult?.completed
    ? 'Saved'
    : calibrationHook.status?.state ?? 'Not run';
  const selectedResolution = parseResolution(resolution);
  const guidance = guidanceFromRejection(calibrationHook.status?.latest_rejection_reason);

  const startCalibrationSequence = async () => {
    try {
      const facingMode = deviceFacingMode(cameraDevice);
      const cameraStatus = facingMode
        ? await deviceCameraHook.start({
            facingMode,
            width: selectedResolution.width,
            height: selectedResolution.height,
            fps: selectedResolution.fps,
          })
        : await cameraHook.runCameraCommand('restart', {
            index: backendCameraIndex(cameraDevice) ?? 0,
            width: selectedResolution.width,
            height: selectedResolution.height,
            fps: selectedResolution.fps,
          });
      if (!cameraStatus) {
        throw new Error(deviceCameraHook.error ?? cameraHook.error ?? 'Camera start failed.');
      }
      const frameWidth = cameraStatus.requested_width ?? selectedResolution.width;
      const frameHeight = cameraStatus.requested_height ?? selectedResolution.height;
      const result = await calibrationHook.start({
        profile_name: profileName,
        profile_type: profileType,
        known_distance_m: refDist / 100,
        face_width_m: faceWidth / 100,
        camera_index: backendCameraIndex(cameraDevice) ?? -1,
        frame_width_px: frameWidth,
        frame_height_px: frameHeight,
        required_valid_samples: 60,
      });
      if (result) {
        onLogAdd('INFO', `Calibration session started: required=${result.required_valid_samples}`);
      }
    } catch (error) {
      onLogAdd('ERROR', error instanceof Error ? error.message : 'Calibration request failed.');
    }
  };

  const handleCancel = async () => {
    await calibrationHook.cancel();
    onLogAdd('INFO', 'Calibration cancelled. Existing saved profiles were left unchanged.');
  };

  const handleRetake = async () => {
    await calibrationHook.cancel();
    onLogAdd('INFO', 'Calibration samples cleared for retake.');
    await startCalibrationSequence();
  };

  const handleUseGeneric = () => {
    setProfileType('generic');
    setProfileName('Generic webcam profile');
    onLogAdd('INFO', 'Generic calibration mode selected. Backend validation is still required before saving.');
  };

  const handleSave = async () => {
    if (!calibrationHook.status?.can_complete) {
      onLogAdd('WARN', 'Cannot save yet. Collect enough valid stable samples first.');
      return;
    }
    const result = await calibrationHook.complete();
    if (result.completed && result.profile) {
      onLogAdd('INFO', `Calibration profile saved: ${result.profile.profile_name}`);
    } else {
      onLogAdd('ERROR', readableCompleteReason(result.reason));
    }
  };

  const handleActivate = async (profileId: string) => {
    const ok = await calibrationHook.activate(profileId);
    onLogAdd(ok ? 'INFO' : 'ERROR', ok ? 'Calibration profile activated.' : 'Profile activation failed.');
  };

  const handleDelete = async (profileId: string, profileNameToDelete: string) => {
    if (!window.confirm(`Delete calibration profile "${profileNameToDelete}"? This cannot be undone.`)) {
      return;
    }
    const ok = await calibrationHook.remove(profileId);
    onLogAdd(ok ? 'WARN' : 'ERROR', ok ? 'Calibration profile deleted.' : 'Profile delete failed.');
  };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Stepper Header Block */}
      <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-6 shadow-md">
        <div className="flex items-center justify-between text-[10px] font-mono tracking-widest text-white/40 uppercase mb-6">
          <span>Calibration Steps</span>
          <span className="text-[#C5A059] font-bold">
            {calibrationHook.status?.can_complete ? 'Step 6 of 6' : isCalibrating ? 'Step 4 of 6' : 'Ready'}
          </span>
        </div>

        {/* Dynamic Stepper Bar */}
        <div className="flex items-center justify-between relative">
          <div className="absolute left-0 right-0 top-1/2 -translate-y-1/2 h-[1px] bg-white/10 -z-10" />
          
          {/* Step 1 */}
          <div className="flex flex-col items-center gap-2 bg-[#050505] px-3 z-10 rounded">
            <div className="w-6 h-6 rounded-full bg-[#C5A059] flex items-center justify-center text-[#050505]">
              <Check className="w-3.5 h-3.5 stroke-[3]" />
            </div>
            <span className="text-[8px] font-mono tracking-widest uppercase text-white/50">Camera Setup</span>
          </div>

          {/* Step 2 */}
          <div className="flex flex-col items-center gap-2 bg-[#050505] px-3 z-10 rounded">
            <div className="w-6 h-6 rounded-full bg-[#C5A059] flex items-center justify-center text-[#050505]">
              <Check className="w-3.5 h-3.5 stroke-[3]" />
            </div>
            <span className="text-[8px] font-mono tracking-widest uppercase text-white/50">Face Dims</span>
          </div>

          {/* Step 3 */}
          <div className="flex flex-col items-center gap-2 bg-[#050505] px-3 z-10 rounded">
            <div className="w-6 h-6 rounded-full bg-[#C5A059] flex items-center justify-center text-[#050505]">
              <Check className="w-3.5 h-3.5 stroke-[3]" />
            </div>
            <span className="text-[8px] font-mono tracking-widest uppercase text-white/50">Ref Dist</span>
          </div>

          {/* Step 4 */}
          <div className="flex flex-col items-center gap-2 bg-[#050505] px-3 z-10 rounded">
            <div className="w-6 h-6 rounded-full border border-[#C5A059] bg-[#050505] flex items-center justify-center text-[#C5A059]">
              <span className="text-[9px] font-mono font-bold">4</span>
            </div>
            <span className="text-[8px] font-mono tracking-widest uppercase text-[#C5A059] font-bold">Sample Capture</span>
          </div>

          {/* Step 5 */}
          <div className="flex flex-col items-center gap-2 bg-[#050505] px-3 z-10 rounded">
            <div className="w-6 h-6 rounded-full border border-white/10 bg-[#050505] flex items-center justify-center text-white/30">
              <span className="text-[9px] font-mono font-bold">5</span>
            </div>
            <span className="text-[8px] font-mono tracking-widest uppercase text-white/30">Validation</span>
          </div>

          {/* Step 6 */}
          <div className="flex flex-col items-center gap-2 bg-[#050505] px-3 z-10 rounded">
            <div className="w-6 h-6 rounded-full border border-white/10 bg-[#050505] flex items-center justify-center text-white/30">
              <span className="text-[9px] font-mono font-bold">6</span>
            </div>
            <span className="text-[8px] font-mono tracking-widest uppercase text-white/30">Save Profile</span>
          </div>
        </div>
      </div>

      {/* Main layout splitting viewfinder and forms */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        
        {/* Viewport - Main left Column */}
        <div className="lg:col-span-8 flex flex-col gap-4">
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-0 overflow-hidden relative shadow-md">
            <CameraViewport
              settings={settings}
              isLive={
                deviceCameraHook.state === 'requesting' ||
                deviceCameraHook.state === 'streaming' ||
                backendMetrics.camera_connected
              }
              isCalibrating={isCalibrating}
              backendMetrics={backendMetrics}
              deviceStream={deviceCameraHook.stream}
              deviceCameraState={deviceCameraHook.state}
              deviceCameraError={deviceCameraHook.error}
            />

            {/* Live calibration status overlay at the bottom */}
            <div className="absolute bottom-0 left-0 right-0 p-5 bg-gradient-to-t from-[#050505]/95 to-transparent flex flex-col gap-2">
              <p className="text-[11px] font-medium text-[#C5A059] text-center animate-pulse tracking-widest font-mono">
                {isCalibrating ? 'CAPTURING COORDINATES • KEEP POSTURE STABLE' : 'CALIBRATION VIEWPORT STABLE'}
              </p>
              <p className="text-[10px] text-white/70 text-center font-mono uppercase tracking-wider">
                {guidance}
              </p>
              
              <div className="w-full bg-white/5 h-1 rounded-full overflow-hidden">
                <div className="bg-[#C5A059] h-full transition-all duration-300" style={{ width: `${Math.min(100, (samplesCount / requiredSamples) * 100)}%` }} />
              </div>

              <div className="flex justify-between text-[9px] font-mono text-white/40 tracking-wider">
                <span>STABLE SAMPLE COORDINATES</span>
                <span className="text-[#C5A059] font-bold">
                  {samplesCount} / {requiredSamples}
                </span>
              </div>
              <div className="flex justify-between text-[9px] font-mono text-white/40 tracking-wider">
                <span>REJECTED SAMPLES</span>
                <span className="text-white/70 font-bold">{rejectedCount}</span>
              </div>
            </div>
          </div>
        </div>

        {/* Configuration Column - Main Right Column */}
        <div className="lg:col-span-4 flex flex-col gap-6">
          
          {/* Configuration Parameters */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col gap-4 shadow-md">
            <h2 className="text-xs font-serif italic text-[#C5A059] border-b border-white/10 pb-2 uppercase tracking-[0.2em] font-normal">
              Configuration
            </h2>

            <div className="flex flex-col gap-1.5">
              <label className="text-[10px] font-mono text-white/40 tracking-widest uppercase">Camera Device</label>
              <select
                value={cameraDevice}
                onChange={(e) => setCameraDevice(e.target.value as CameraInput)}
                className="w-full bg-[#050505] border border-white/10 text-xs font-mono text-white/90 rounded p-2.5 focus:border-[#C5A059] outline-none"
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
              <label className="text-[10px] font-mono text-white/40 tracking-widest uppercase">Resolution Mode</label>
              <select
                value={resolution}
                onChange={(e) => setResolution(e.target.value)}
                className="w-full bg-[#050505] border border-white/10 text-xs font-mono text-white/90 rounded p-2.5 focus:border-[#C5A059] outline-none"
              >
                <option value="640x480@30">640x480 @ 30fps</option>
                <option value="1280x720@30">1280x720 @ 30fps</option>
                <option value="1920x1080@30">1920x1080 @ 30fps</option>
              </select>
            </div>

            <div className="flex flex-col gap-1.5">
              <label className="text-[10px] font-mono text-white/40 tracking-widest uppercase">Profile Type</label>
              <select
                value={profileType}
                onChange={(e) => setProfileType(e.target.value as 'personalised' | 'generic')}
                className="w-full bg-[#050505] border border-white/10 text-xs font-mono text-white/90 rounded p-2.5 focus:border-[#C5A059] outline-none"
              >
                <option value="personalised">Personalised one-point</option>
                <option value="generic">Generic fallback</option>
              </select>
            </div>

            {/* Width Inputs */}
            <div className="grid grid-cols-2 gap-3.5">
              <div className="flex flex-col gap-1.5">
                <label className="text-[10px] font-mono text-white/40 tracking-widest uppercase">Face Width (cm)</label>
                <input
                  type="number"
                  value={faceWidth}
                  onChange={(e) => setFaceWidth(Number(e.target.value))}
                  step="0.1"
                  className="w-full bg-[#050505] border border-white/10 text-xs font-mono text-[#C5A059] rounded p-2.5 outline-none text-right font-bold"
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <label className="text-[10px] font-mono text-white/40 tracking-widest uppercase">Ref Dist (cm)</label>
                <input
                  type="number"
                  value={refDist}
                  onChange={(e) => setRefDist(Number(e.target.value))}
                  step="0.5"
                  className="w-full bg-[#050505] border border-white/10 text-xs font-mono text-[#C5A059] rounded p-2.5 outline-none text-right font-bold"
                />
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <label className="text-[10px] font-mono text-white/40 tracking-widest uppercase">Profile Name</label>
              <input
                type="text"
                value={profileName}
                onChange={(e) => setProfileName(e.target.value)}
                className="w-full bg-[#050505] border border-white/10 text-xs text-white/90 rounded p-2.5 outline-none font-mono"
                placeholder="Desk Setup 1"
              />
            </div>
          </div>

          {/* Results Computed Telemetry Panel */}
          <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-col justify-between flex-1 gap-6 shadow-md">
            <div>
              <h2 className="text-xs font-serif italic text-[#C5A059] border-b border-white/10 pb-2 uppercase tracking-[0.2em] font-normal">
                Computed Parameters
              </h2>

              <div className="grid grid-cols-2 gap-y-4 gap-x-2 mt-2">
                <div>
                  <p className="text-[8px] font-mono text-white/40 tracking-widest mb-0.5 uppercase">FOCAL LENGTH</p>
                  <p className="text-base font-mono font-bold text-white/95">
                    {computedFocal?.toFixed(1) ?? '--'}<span className="text-[10px] text-white/40 font-normal ml-1">px</span>
                  </p>
                </div>

                <div>
                  <p className="text-[8px] font-mono text-white/40 tracking-widest mb-0.5 uppercase">STD DEVIATION</p>
                  <p className="text-base font-mono font-bold text-[#C5A059]">
                    {computedStdDev !== null ? `±${computedStdDev.toFixed(2)}` : '--'}<span className="text-[10px] text-white/40 font-normal ml-1">px</span>
                  </p>
                </div>

                <div>
                  <p className="text-[8px] font-mono text-white/40 tracking-widest mb-0.5 uppercase">QUALITY SCORE</p>
                  <p className="text-base font-mono font-bold text-[#C5A059]">
                    {computedScore?.toFixed(1) ?? '--'}<span className="text-[10px] text-white/40 font-normal ml-1">/100</span>
                  </p>
                </div>

                <div>
                  <p className="text-[8px] font-mono text-white/40 tracking-widest mb-0.5 uppercase">LAST COMPILED</p>
                  <p className="text-xs font-mono font-bold text-white/70 mt-1 uppercase tracking-wide">{lastRunText}</p>
                </div>
              </div>
            </div>

            {/* Action sequence list */}
            <div className="flex flex-col gap-2 pt-4">
              <button
                onClick={startCalibrationSequence}
                disabled={isCalibrating || calibrationHook.state === 'loading'}
                className={`w-full py-2.5 rounded font-bold text-xs uppercase tracking-widest transition-all duration-300 ${
                  isCalibrating
                    ? 'bg-[#C5A059]/10 text-[#C5A059]/60 border border-[#C5A059]/20 cursor-not-allowed animate-pulse'
                    : 'bg-[#C5A059] text-[#050505] hover:bg-[#D5B069] shadow-[0_2px_10px_rgba(197,160,89,0.2)]'
                }`}
              >
                {isCalibrating ? 'CALIBRATING SEQUENCE...' : 'Begin Calibration'}
              </button>

              <div className="grid grid-cols-2 gap-2">
                <button
                  onClick={handleCancel}
                  disabled={!isCalibrating}
                  className="py-1.5 rounded border border-white/10 text-[10px] uppercase font-mono tracking-wider text-white/90 hover:bg-white/5 hover:text-[#C5A059] transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Cancel
                </button>
                <button
                  onClick={handleRetake}
                  disabled={!isCalibrating}
                  className="py-1.5 rounded border border-white/10 text-[10px] uppercase font-mono tracking-wider text-white/90 hover:bg-white/5 hover:text-[#C5A059] transition-colors"
                >
                  Reset / Retake
                </button>
                <button
                  onClick={handleSave}
                  disabled={!calibrationHook.status?.can_complete}
                  className="py-1.5 rounded border border-[#C5A059]/30 text-[10px] uppercase font-mono tracking-wider text-[#C5A059] hover:bg-[#C5A059]/10 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Save
                </button>
                <button
                  onClick={handleUseGeneric}
                  className="py-1.5 rounded border border-white/10 text-[10px] uppercase font-mono tracking-wider text-white/90 hover:bg-white/5 hover:text-[#C5A059] transition-colors"
                >
                  Generic
                </button>
              </div>

              {(calibrationHook.error || calibrationHook.completeResult?.reason) && (
                <div className="px-3 py-2 bg-red-950/20 border border-red-500/30 rounded text-[10px] text-red-200">
                  {calibrationHook.error ?? readableCompleteReason(calibrationHook.completeResult?.reason)}
                </div>
              )}
            </div>
          </div>

        </div>
      </div>

      <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 shadow-md">
        <h2 className="text-xs font-serif italic text-[#C5A059] border-b border-white/10 pb-2 uppercase tracking-[0.2em] font-normal">
          Saved Profiles
        </h2>
        <div className="mt-4 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {calibrationHook.profiles.length === 0 ? (
            <div className="col-span-full px-3 py-8 bg-[#050505] border border-white/10 rounded text-center text-xs text-white/40">
              No saved calibration profiles yet. Complete validation before saving.
            </div>
          ) : (
            calibrationHook.profiles.map((profile) => (
              <div key={profile.profile_id} className="bg-[#050505] border border-white/10 rounded p-3 flex flex-col gap-3">
                <div>
                  <div className="text-xs font-mono font-bold text-white/90">{profile.profile_name}</div>
                  <div className="text-[9px] font-mono text-white/40 uppercase">
                    {profile.profile_type} • {profile.camera_resolution.width}x{profile.camera_resolution.height}
                  </div>
                </div>
                <div className="grid grid-cols-3 gap-2 text-[10px] font-mono">
                  <span className="text-white/40">fx <b className="text-white/80">{profile.focal_length_px.toFixed(0)}</b></span>
                  <span className="text-white/40">std <b className="text-white/80">{profile.face_width_stddev_px.toFixed(1)}</b></span>
                  <span className="text-white/40">q <b className="text-[#C5A059]">{profile.quality_score.toFixed(0)}</b></span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    onClick={() => handleActivate(profile.profile_id)}
                    className="py-1.5 rounded border border-[#C5A059]/30 text-[10px] uppercase font-mono tracking-wider text-[#C5A059] hover:bg-[#C5A059]/10 transition-colors"
                  >
                    Activate
                  </button>
                  {profile.profile_id === 'builtin-generic' ? (
                    <span className="flex items-center justify-center py-1.5 rounded border border-white/10 text-[10px] uppercase font-mono tracking-wider text-white/35">
                      Built-in
                    </span>
                  ) : (
                    <button
                      onClick={() => handleDelete(profile.profile_id, profile.profile_name)}
                      className="py-1.5 rounded border border-red-500/30 text-[10px] uppercase font-mono tracking-wider text-red-300 hover:bg-red-950/20 transition-colors"
                    >
                      Delete
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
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

function guidanceFromRejection(reason: string | null | undefined): string {
  switch (reason) {
    case 'face_width_too_small':
      return 'Move closer';
    case 'distance_out_of_range':
      return 'Move farther';
    case 'excessive_head_rotation':
      return 'Face the camera';
    case 'low_confidence':
      return 'Improve lighting';
    case 'unstable_face':
    case 'duplicate_frame':
      return 'Keep still';
    case 'not_exactly_one_face':
      return 'Only one person should be visible';
    case 'face_not_fully_in_frame':
      return 'Keep your full face inside the guide';
    case 'selected_face_missing':
    case 'no_detection_result':
      return 'Move into the guide';
    default:
      return 'Keep still and face the camera';
  }
}

function readableCompleteReason(reason: string | null | undefined): string {
  switch (reason) {
    case 'insufficient_valid_samples':
      return 'Collect more valid stable samples before saving.';
    case 'no_active_calibration_session':
      return 'Start a calibration session before saving.';
    default:
      return reason ?? 'Calibration could not be saved.';
  }
}
