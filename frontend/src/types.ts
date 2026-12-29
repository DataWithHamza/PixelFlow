export type FilterType =
  | 'grayscale'
  | 'gaussian_blur'
  | 'sharpen'
  | 'canny'
  | 'brightness'
  | 'contrast'
  | 'resize';

export type JobMode = 'serial' | 'parallel' | 'benchmark';
export type JobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled' | 'interrupted';
export type ItemStatus = 'pending' | 'active' | 'completed' | 'failed' | 'cancelled';
export type ExportFormat = 'png' | 'jpeg';

export interface FilterStep {
  id: string;
  type: FilterType;
  enabled: boolean;
  params: Record<string, number | boolean>;
}

export interface ExportConfig {
  format: ExportFormat;
  jpeg_quality: number;
}

export interface PipelineConfig {
  steps: FilterStep[];
  export: ExportConfig;
}

export interface NamedPreset {
  id: string;
  name: string;
  description: string;
  builtin?: boolean;
  pipeline: PipelineConfig;
}

export interface UploadedImageMeta {
  item_id: string;
  order_index: number;
  original_filename: string;
  output_filename: string;
  format: string | null;
  width: number | null;
  height: number | null;
  size_bytes: number;
  has_alpha: boolean;
  exif_rotated: boolean;
  valid: boolean;
  error: string | null;
  thumbnail_url: string | null;
}

export interface BatchUploadResponse {
  batch_id: string;
  created_at: string;
  total_files: number;
  valid_files: number;
  invalid_files: number;
  items: UploadedImageMeta[];
}

export interface PreviewResponse {
  original_width: number;
  original_height: number;
  preview_input_width: number;
  preview_input_height: number;
  preview_output_width: number;
  preview_output_height: number;
  downscaled: boolean;
  has_alpha: boolean;
  before_data_url: string;
  after_data_url: string;
  scale_note: string;
}

export interface JobItemInfo {
  item_id: string;
  order_index: number;
  original_filename: string;
  output_filename: string;
  status: ItemStatus;
  input_width: number | null;
  input_height: number | null;
  output_width: number | null;
  output_height: number | null;
  input_bytes: number;
  output_bytes: number;
  has_alpha: boolean;
  worker_pid: number | null;
  started_offset_ms: number | null;
  ended_offset_ms: number | null;
  duration_ms: number | null;
  error: string | null;
  download_url: string | null;
}

export interface BenchmarkTrialRecord {
  mode: string;
  requested_workers: number;
  actual_workers: number;
  trial_index: number;
  is_warmup: boolean;
  elapsed_seconds: number;
  pool_startup_seconds: number;
  successful_images: number;
  failed_images: number;
  equivalent_outputs: boolean;
  throughput_img_per_s: number;
  peak_rss_mb: number;
  avg_cpu_normalized_pct: number;
  peak_cpu_normalized_pct: number;
  avg_cpu_raw_pct: number;
  cap_reason: string | null;
}

export interface WorkerSpanRecord {
  mode: string;
  actual_workers: number;
  trial_index: number;
  item_id: string;
  order_index: number;
  original_filename: string;
  worker_pid: number;
  start_offset_ms: number;
  end_offset_ms: number;
  duration_ms: number;
}

export interface BenchmarkModeSummary {
  mode: string;
  requested_workers: number;
  actual_workers: number;
  cap_reason: string | null;
  pool_startup_seconds: number;
  trial_seconds: number[];
  median_seconds: number;
  min_seconds: number;
  max_seconds: number;
  speedup: number | null;
  efficiency_pct: number | null;
  time_saved_pct: number | null;
  throughput_img_per_s: number;
  peak_rss_mb: number;
  avg_cpu_normalized_pct: number;
  peak_cpu_normalized_pct: number;
  all_complete_and_equivalent: boolean;
}

export interface BenchmarkReport {
  hardware: Record<string, any>;
  batch_stats: {
    image_count: number;
    total_input_bytes: number;
    resolutions: string[];
    export_format: string;
    trials_per_mode: number;
    warmup_included: boolean;
  };
  pipeline: PipelineConfig;
  serial_median_seconds: number | null;
  summaries: BenchmarkModeSummary[];
  trials: BenchmarkTrialRecord[];
  worker_spans: WorkerSpanRecord[];
  cpu_normalization_note: string;
  ram_unit_note: string;
  limitations: string[];
}

export interface JobResponse {
  job_id: string;
  batch_id: string | null;
  mode: JobMode;
  status: JobStatus;
  requested_workers: number;
  actual_workers: number;
  worker_cap_reason: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  elapsed_seconds: number | null;
  pool_startup_seconds: number | null;
  total_items: number;
  pending_count: number;
  active_count: number;
  completed_count: number;
  failed_count: number;
  cancelled_count: number;
  pipeline: PipelineConfig;
  items: JobItemInfo[];
  benchmark_report: BenchmarkReport | null;
  error: string | null;
  zip_download_url: string | null;
}

export interface JobSummary {
  job_id: string;
  mode: JobMode;
  status: JobStatus;
  requested_workers: number;
  actual_workers: number;
  created_at: string;
  completed_at: string | null;
  elapsed_seconds: number | null;
  total_items: number;
  completed_count: number;
  failed_count: number;
  export_format: string;
  step_names: string[];
}

export interface HealthResponse {
  status: string;
  python_version: string;
  opencv_version: string;
  logical_cpus: number;
  physical_cores: number | null;
  total_ram_mb: number;
  available_ram_mb: number;
  max_recommended_workers: number;
  worker_ram_budget_mb: number;
  active_jobs: number;
}
