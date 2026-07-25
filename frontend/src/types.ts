/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

export type ActiveScreen = 'live' | 'calibration' | 'analytics' | 'performance' | 'settings';

export interface EstimationSettings {
  lensUndistortion: boolean;
  frameIntervals: number;
  overlayTheme: string;
  showCrosshairs: boolean;
  confidenceThreshold: number;
  faceWidthAssumption: number; // in mm, e.g. 145
  emaAlpha: number; // 0.0 to 1.0, e.g. 0.15
  outlierThreshold: number; // Z-Score, e.g. 2.5
  maxReliableDistance: number; // e.g. 5.0
  enableYawPitchComp: boolean;
  autoDropFrames: boolean;
}

export interface LogEntry {
  id: string;
  timestamp: string;
  level: 'INFO' | 'WARN' | 'ERROR';
  message: string;
}

export interface BenchmarkMetric {
  id: string;
  timestamp: string;
  rawDist: number | null;
  filteredDist: number | null;
  error: number | null;
  delta: number | null;
}
