import { FilterStep, FilterType, NamedPreset, PipelineConfig } from './types';

export interface FilterDefinition {
  type: FilterType;
  label: string;
  description: string;
  defaultParams: Record<string, number | boolean>;
}

export const FILTER_DEFINITIONS: Record<FilterType, FilterDefinition> = {
  grayscale: {
    type: 'grayscale',
    label: 'Grayscale',
    description: 'Converts color image to luminance grayscale (3-channel for downstream compatibility).',
    defaultParams: {},
  },
  gaussian_blur: {
    type: 'gaussian_blur',
    label: 'Gaussian Blur',
    description: 'Smooths noise with odd positive kernel (1–31) and configurable sigma (0–10).',
    defaultParams: { kernel_size: 5, sigma: 0 },
  },
  sharpen: {
    type: 'sharpen',
    label: 'Sharpen',
    description: 'Unsharp mask edge enhancement (strength 0.0–3.0).',
    defaultParams: { amount: 1.0 },
  },
  canny: {
    type: 'canny',
    label: 'Canny Edges',
    description: 'Converts to grayscale before Canny; enforces Low < High thresholds (0–255).',
    defaultParams: { low_threshold: 50, high_threshold: 150 },
  },
  brightness: {
    type: 'brightness',
    label: 'Brightness',
    description: 'Additive luminance shift (-100 to +100) clipped safely to [0, 255].',
    defaultParams: { delta: 0 },
  },
  contrast: {
    type: 'contrast',
    label: 'Contrast',
    description: 'Linear contrast scaling around midpoint 128 (0.2x to 3.0x).',
    defaultParams: { factor: 1.0 },
  },
  resize: {
    type: 'resize',
    label: 'Resize',
    description: 'Uses INTER_AREA for shrinking and INTER_LINEAR for enlargement.',
    defaultParams: { width: 1280, height: 720, lock_aspect: true, no_upscale: true },
  },
};

export function createStep(type: FilterType, overrides?: Record<string, number | boolean>, enabled = true): FilterStep {
  return {
    id: `${type}_${Math.random().toString(36).slice(2, 8)}`,
    type,
    enabled,
    params: { ...FILTER_DEFINITIONS[type].defaultParams, ...(overrides || {}) },
  };
}

export function createDefaultPipeline(): PipelineConfig {
  return {
    steps: [
      createStep('grayscale', {}, false),
      createStep('gaussian_blur', { kernel_size: 5, sigma: 0 }, false),
      createStep('sharpen', { amount: 1.0 }, true),
      createStep('contrast', { factor: 1.15 }, true),
      createStep('brightness', { delta: 0 }, false),
      createStep('canny', { low_threshold: 50, high_threshold: 150 }, false),
      createStep('resize', { width: 1280, height: 720, lock_aspect: true, no_upscale: true }, false),
    ],
    export: { format: 'png', jpeg_quality: 90 },
  };
}

export const BUILTIN_PRESETS: NamedPreset[] = [
  {
    id: 'preset_document_cleanup',
    name: 'Document Cleanup',
    description: 'Grayscale, boost contrast, and sharpen text edges for scanned documents.',
    builtin: true,
    pipeline: {
      steps: [
        createStep('grayscale', {}, true),
        createStep('contrast', { factor: 1.35 }, true),
        createStep('brightness', { delta: 10 }, true),
        createStep('sharpen', { amount: 1.2 }, true),
      ],
      export: { format: 'png', jpeg_quality: 90 },
    },
  },
  {
    id: 'preset_edge_map',
    name: 'Edge Map',
    description: 'Grayscale + Gaussian denoise + Canny edge detector.',
    builtin: true,
    pipeline: {
      steps: [
        createStep('grayscale', {}, true),
        createStep('gaussian_blur', { kernel_size: 5, sigma: 1.2 }, true),
        createStep('canny', { low_threshold: 50, high_threshold: 150 }, true),
      ],
      export: { format: 'png', jpeg_quality: 90 },
    },
  },
  {
    id: 'preset_thumbnails',
    name: 'Thumbnails',
    description: 'Mild sharpen and aspect-locked resize to 640x480 JPEG without upscaling.',
    builtin: true,
    pipeline: {
      steps: [
        createStep('sharpen', { amount: 0.6 }, true),
        createStep('resize', { width: 640, height: 480, lock_aspect: true, no_upscale: true }, true),
      ],
      export: { format: 'jpeg', jpeg_quality: 85 },
    },
  },
];

export const CUSTOM_PRESETS_KEY = 'pixelflow_custom_presets_v1';
export const ACTIVE_JOB_KEY = 'pixelflow_active_job_id_v1';
export const ACTIVE_BATCH_KEY = 'pixelflow_active_batch_v1';
