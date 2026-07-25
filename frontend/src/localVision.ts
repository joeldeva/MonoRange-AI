import {
  FaceDetector,
  FilesetResolver,
  type Detection,
} from '@mediapipe/tasks-vision';

export interface LocalVisionFace {
  x: number;
  y: number;
  width: number;
  height: number;
  centerX: number;
  centerY: number;
  confidence: number;
}

export interface LocalVisionMetrics {
  source: 'browser';
  status: 'loading_model' | 'camera_ready' | 'face_tracked' | 'no_face' | 'model_error';
  valid: boolean;
  distanceM: number | null;
  filteredDistanceM: number | null;
  angleDeg: number | null;
  filteredAngleDeg: number | null;
  lateralOffsetM: number | null;
  confidence: number;
  qualityScore: number;
  detectorFps: number;
  latencyMs: number;
  faceCount: number;
  selectedFace: LocalVisionFace | null;
  frameWidth: number;
  frameHeight: number;
  warnings: string[];
  guidanceState: string;
  rejectionReason: string | null;
  timestamp: number;
}

interface LocalVisionEstimatorOptions {
  maximumHistory: number;
  minimumFaceWidthPx: number;
  assumedFaceWidthM: number;
  horizontalFovDeg: number;
  emaAlpha: number;
}

const DEFAULT_OPTIONS: LocalVisionEstimatorOptions = {
  maximumHistory: 37,
  minimumFaceWidthPx: 24,
  assumedFaceWidthM: 0.145,
  horizontalFovDeg: 60,
  emaAlpha: 0.28,
};

const WASM_ROOT = '/mediapipe/wasm';
const MODEL_PATH = '/models/blaze_face_short_range.tflite';

let detectorPromise: Promise<FaceDetector> | null = null;

export function createInitialLocalVisionMetrics(): LocalVisionMetrics {
  return {
    source: 'browser',
    status: 'camera_ready',
    valid: false,
    distanceM: null,
    filteredDistanceM: null,
    angleDeg: null,
    filteredAngleDeg: null,
    lateralOffsetM: null,
    confidence: 0,
    qualityScore: 0,
    detectorFps: 0,
    latencyMs: 0,
    faceCount: 0,
    selectedFace: null,
    frameWidth: 0,
    frameHeight: 0,
    warnings: ['browser_local_estimator'],
    guidanceState: 'Pose unavailable - using basic estimate',
    rejectionReason: 'no_face',
    timestamp: Date.now(),
  };
}

export class LocalVisionEstimator {
  private detector: FaceDetector | null = null;
  private detectorFpsEma = 0;
  private lastDetectionAt: number | null = null;
  private filteredDistance: number | null = null;
  private filteredAngle: number | null = null;
  private readonly distanceHistory: number[] = [];
  private readonly angleHistory: number[] = [];
  private readonly options: LocalVisionEstimatorOptions;

  constructor(options: Partial<LocalVisionEstimatorOptions> = {}) {
    this.options = { ...DEFAULT_OPTIONS, ...options };
  }

  async initialize(): Promise<void> {
    this.detector = await getFaceDetector();
  }

  detect(video: HTMLVideoElement, timestampMs: number): LocalVisionMetrics {
    const observedAt = Date.now();
    if (!this.detector) {
      return {
        ...createInitialLocalVisionMetrics(),
        status: 'loading_model',
        rejectionReason: 'model_loading',
        timestamp: observedAt,
      };
    }

    const frameWidth = video.videoWidth;
    const frameHeight = video.videoHeight;
    const start = performance.now();
    const result = this.detector.detectForVideo(video, timestampMs);
    const latencyMs = performance.now() - start;
    const actualFps =
      this.lastDetectionAt === null || observedAt <= this.lastDetectionAt
        ? 0
        : 1000 / (observedAt - this.lastDetectionAt);
    this.lastDetectionAt = observedAt;
    if (actualFps > 0) {
      this.detectorFpsEma = updateEma(this.detectorFpsEma, actualFps, 0.18);
    }

    const faces = result.detections
      .map((detection) => detectionToFace(detection, frameWidth, frameHeight))
      .filter((face): face is LocalVisionFace => face !== null);
    const selectedFace = selectLargestFace(faces);

    if (!selectedFace) {
      return this.invalidResult({
        status: 'no_face',
        frameWidth,
        frameHeight,
        latencyMs,
        faceCount: 0,
        warnings: ['no_face', 'browser_local_estimator'],
        rejectionReason: 'no_face',
        timestamp: observedAt,
      });
    }

    const geometry = estimateGeometry(selectedFace, frameWidth, frameHeight, this.options);
    if (isInvalidGeometry(geometry)) {
      return this.invalidResult({
        status: 'no_face',
        frameWidth,
        frameHeight,
        latencyMs,
        faceCount: faces.length,
        selectedFace,
        confidence: selectedFace.confidence,
        warnings: [geometry.reason, 'browser_local_estimator'],
        rejectionReason: geometry.reason,
        timestamp: observedAt,
      });
    }

    this.filteredDistance =
      this.filteredDistance === null
        ? geometry.distanceM
        : updateEma(this.filteredDistance, geometry.distanceM, this.options.emaAlpha);
    this.filteredAngle =
      this.filteredAngle === null
        ? geometry.angleDeg
        : updateEma(this.filteredAngle, geometry.angleDeg, this.options.emaAlpha);
    this.pushBounded(this.distanceHistory, this.filteredDistance);
    this.pushBounded(this.angleHistory, this.filteredAngle);

    const jitterPenalty = Math.min(25, standardDeviation(this.distanceHistory) * 18);
    const sizeScore = clamp((selectedFace.width / Math.max(1, frameWidth)) * 180, 0, 30);
    const confidenceScore = selectedFace.confidence * 45;
    const qualityScore = clamp(20 + confidenceScore + sizeScore - jitterPenalty, 0, 100);
    const warnings = ['browser_local_estimator'];
    if (faces.length > 1) warnings.push('multiple_faces');
    if (selectedFace.x <= 1 || selectedFace.y <= 1 || selectedFace.x + selectedFace.width >= frameWidth - 1) {
      warnings.push('face_near_boundary');
    }

    return {
      source: 'browser',
      status: 'face_tracked',
      valid: true,
      distanceM: geometry.distanceM,
      filteredDistanceM: this.filteredDistance,
      angleDeg: geometry.angleDeg,
      filteredAngleDeg: this.filteredAngle,
      lateralOffsetM: geometry.lateralOffsetM,
      confidence: selectedFace.confidence,
      qualityScore,
      detectorFps: this.detectorFpsEma,
      latencyMs,
      faceCount: faces.length,
      selectedFace,
      frameWidth,
      frameHeight,
      warnings,
      guidanceState: 'Pose unavailable - using basic estimate',
      rejectionReason: null,
      timestamp: observedAt,
    };
  }

  reset(): void {
    this.filteredDistance = null;
    this.filteredAngle = null;
    this.lastDetectionAt = null;
    this.detectorFpsEma = 0;
    this.distanceHistory.length = 0;
    this.angleHistory.length = 0;
  }

  private invalidResult(input: {
    status: LocalVisionMetrics['status'];
    frameWidth: number;
    frameHeight: number;
    latencyMs: number;
    faceCount: number;
    selectedFace?: LocalVisionFace | null;
    confidence?: number;
    warnings: string[];
    rejectionReason: string;
    timestamp: number;
  }): LocalVisionMetrics {
    return {
      source: 'browser',
      status: input.status,
      valid: false,
      distanceM: null,
      filteredDistanceM: null,
      angleDeg: null,
      filteredAngleDeg: null,
      lateralOffsetM: null,
      confidence: input.confidence ?? 0,
      qualityScore: 0,
      detectorFps: this.detectorFpsEma,
      latencyMs: input.latencyMs,
      faceCount: input.faceCount,
      selectedFace: input.selectedFace ?? null,
      frameWidth: input.frameWidth,
      frameHeight: input.frameHeight,
      warnings: input.warnings,
      guidanceState: 'Face forward for best accuracy',
      rejectionReason: input.rejectionReason,
      timestamp: input.timestamp,
    };
  }

  private pushBounded(values: number[], value: number): void {
    values.push(value);
    if (values.length > this.options.maximumHistory) values.splice(0, values.length - this.options.maximumHistory);
  }
}

async function getFaceDetector(): Promise<FaceDetector> {
  if (!detectorPromise) {
    detectorPromise = FilesetResolver.forVisionTasks(WASM_ROOT).then((vision) =>
      FaceDetector.createFromOptions(vision, {
        baseOptions: {
          modelAssetPath: MODEL_PATH,
          delegate: 'CPU',
        },
        minDetectionConfidence: 0.5,
        minSuppressionThreshold: 0.3,
        runningMode: 'VIDEO',
      }),
    );
  }
  return detectorPromise;
}

function detectionToFace(
  detection: Detection,
  frameWidth: number,
  frameHeight: number,
): LocalVisionFace | null {
  const box = detection.boundingBox;
  if (!box) return null;
  const x = clamp(box.originX, 0, frameWidth);
  const y = clamp(box.originY, 0, frameHeight);
  const width = clamp(box.width, 0, frameWidth - x);
  const height = clamp(box.height, 0, frameHeight - y);
  if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) return null;
  return {
    x,
    y,
    width,
    height,
    centerX: x + width / 2,
    centerY: y + height / 2,
    confidence: clamp(detection.categories[0]?.score ?? 0, 0, 1),
  };
}

function selectLargestFace(faces: LocalVisionFace[]): LocalVisionFace | null {
  return faces.reduce<LocalVisionFace | null>((selected, face) => {
    if (!selected) return face;
    return face.width * face.height > selected.width * selected.height ? face : selected;
  }, null);
}

function estimateGeometry(
  face: LocalVisionFace,
  frameWidth: number,
  frameHeight: number,
  options: LocalVisionEstimatorOptions,
): GeometryResult {
  if (!Number.isFinite(frameWidth) || !Number.isFinite(frameHeight) || frameWidth <= 0 || frameHeight <= 0) {
    return { valid: false, reason: 'invalid_frame_size' };
  }
  if (!Number.isFinite(face.width) || face.width < options.minimumFaceWidthPx) {
    return { valid: false, reason: 'face_too_small' };
  }
  const focalLengthPx = (frameWidth / 2) / Math.tan(degreesToRadians(options.horizontalFovDeg) / 2);
  const principalPointX = frameWidth / 2;
  const distanceM = (focalLengthPx * options.assumedFaceWidthM) / face.width;
  const angleRad = Math.atan((face.centerX - principalPointX) / focalLengthPx);
  const angleDeg = radiansToDegrees(angleRad);
  const lateralOffsetM = distanceM * Math.tan(angleRad);

  if (![focalLengthPx, distanceM, angleRad, angleDeg, lateralOffsetM].every(Number.isFinite)) {
    return { valid: false, reason: 'non_finite_geometry' };
  }
  if (distanceM < 0.2 || distanceM > 6) {
    return { valid: false, reason: 'distance_out_of_range' };
  }
  return { valid: true, distanceM, angleDeg, lateralOffsetM };
}

type GeometryResult =
  | {
      valid: true;
      distanceM: number;
      angleDeg: number;
      lateralOffsetM: number;
    }
  | { valid: false; reason: string };

function isInvalidGeometry(result: GeometryResult): result is Extract<GeometryResult, { valid: false }> {
  return result.valid === false;
}

function updateEma(previous: number, next: number, alpha: number): number {
  if (!Number.isFinite(previous) || previous <= 0) return next;
  return previous + alpha * (next - previous);
}

function standardDeviation(values: number[]): number {
  if (values.length < 2) return 0;
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
  const variance = values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / values.length;
  return Math.sqrt(variance);
}

function degreesToRadians(value: number): number {
  return (value * Math.PI) / 180;
}

function radiansToDegrees(value: number): number {
  return (value * 180) / Math.PI;
}

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value));
}
