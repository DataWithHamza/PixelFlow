from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator


FilterType = Literal[
    "grayscale",
    "gaussian_blur",
    "sharpen",
    "canny",
    "brightness",
    "contrast",
    "resize",
]

JobMode = Literal["serial", "parallel", "benchmark"]
JobStatus = Literal["queued", "running", "completed", "failed", "cancelled", "interrupted"]
ItemStatus = Literal["pending", "active", "completed", "failed", "cancelled"]
ExportFormat = Literal["png", "jpeg"]


class GrayscaleParams(BaseModel):
    pass


class GaussianBlurParams(BaseModel):
    kernel_size: int = Field(default=5, ge=1, le=51)
    sigma: float = Field(default=0.0, ge=0.0, le=25.0)

    @model_validator(mode="after")
    def validate_odd_kernel(self) -> GaussianBlurParams:
        if self.kernel_size % 2 == 0:
            raise ValueError("Gaussian blur kernel_size must be an odd positive integer.")
        return self


class SharpenParams(BaseModel):
    amount: float = Field(default=1.0, ge=0.0, le=3.0)


class CannyParams(BaseModel):
    low_threshold: int = Field(default=50, ge=0, le=254)
    high_threshold: int = Field(default=150, ge=1, le=255)

    @model_validator(mode="after")
    def validate_ordered_thresholds(self) -> CannyParams:
        if self.low_threshold >= self.high_threshold:
            raise ValueError("Canny low_threshold must be strictly less than high_threshold.")
        return self


class BrightnessParams(BaseModel):
    delta: int = Field(default=0, ge=-100, le=100)


class ContrastParams(BaseModel):
    factor: float = Field(default=1.0, ge=0.2, le=3.0)


class ResizeParams(BaseModel):
    width: int = Field(default=1280, ge=1, le=12000)
    height: int = Field(default=720, ge=1, le=12000)
    lock_aspect: bool = True
    no_upscale: bool = True


PARAM_MODELS: dict[str, type[BaseModel]] = {
    "grayscale": GrayscaleParams,
    "gaussian_blur": GaussianBlurParams,
    "sharpen": SharpenParams,
    "canny": CannyParams,
    "brightness": BrightnessParams,
    "contrast": ContrastParams,
    "resize": ResizeParams,
}


class FilterStep(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    type: FilterType
    enabled: bool = True
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_step_params(self) -> FilterStep:
        model_cls = PARAM_MODELS[self.type]
        validated = model_cls.model_validate(self.params)
        self.params = validated.model_dump()
        return self


class ExportConfig(BaseModel):
    format: ExportFormat = "png"
    jpeg_quality: int = Field(default=90, ge=1, le=100)


class PipelineConfig(BaseModel):
    steps: list[FilterStep] = Field(default_factory=list)
    export: ExportConfig = Field(default_factory=ExportConfig)


class BenchmarkConfig(BaseModel):
    worker_counts: list[int] = Field(default_factory=lambda: [1, 2, 4, 8])
    trials: int = Field(default=3, ge=3, le=10)
    warmup: bool = True

    @model_validator(mode="after")
    def validate_workers(self) -> BenchmarkConfig:
        cleaned = sorted({w for w in self.worker_counts if w >= 1})
        if not cleaned:
            raise ValueError("Benchmark requires at least one valid worker count >= 1.")
        self.worker_counts = cleaned
        return self


class JobCreateFromBatchRequest(BaseModel):
    batch_id: str
    mode: JobMode = "parallel"
    workers: int = Field(default=4, ge=1, le=64)
    pipeline: PipelineConfig
    benchmark: BenchmarkConfig | None = None


class UploadedImageMeta(BaseModel):
    item_id: str
    order_index: int
    original_filename: str
    output_filename: str
    format: str | None = None
    width: int | None = None
    height: int | None = None
    size_bytes: int
    has_alpha: bool = False
    exif_rotated: bool = False
    valid: bool = True
    error: str | None = None
    thumbnail_url: str | None = None


class BatchUploadResponse(BaseModel):
    batch_id: str
    created_at: str
    total_files: int
    valid_files: int
    invalid_files: int
    items: list[UploadedImageMeta]


class JobItemInfo(BaseModel):
    item_id: str
    order_index: int
    original_filename: str
    output_filename: str
    status: ItemStatus
    input_width: int | None = None
    input_height: int | None = None
    output_width: int | None = None
    output_height: int | None = None
    input_bytes: int = 0
    output_bytes: int = 0
    has_alpha: bool = False
    worker_pid: int | None = None
    started_offset_ms: float | None = None
    ended_offset_ms: float | None = None
    duration_ms: float | None = None
    error: str | None = None
    download_url: str | None = None


class BenchmarkTrialRecord(BaseModel):
    mode: str  # "serial" or "parallel"
    requested_workers: int
    actual_workers: int
    trial_index: int  # 0 = warmup (excluded), >= 1 = measured
    is_warmup: bool = False
    elapsed_seconds: float
    pool_startup_seconds: float = 0.0
    successful_images: int
    failed_images: int
    equivalent_outputs: bool
    throughput_img_per_s: float
    peak_rss_mb: float
    avg_cpu_normalized_pct: float
    peak_cpu_normalized_pct: float
    avg_cpu_raw_pct: float
    cap_reason: str | None = None


class WorkerSpanRecord(BaseModel):
    mode: str
    actual_workers: int
    trial_index: int
    item_id: str
    order_index: int
    original_filename: str
    worker_pid: int
    start_offset_ms: float
    end_offset_ms: float
    duration_ms: float


class BenchmarkModeSummary(BaseModel):
    mode: str
    requested_workers: int
    actual_workers: int
    cap_reason: str | None = None
    pool_startup_seconds: float = 0.0
    trial_seconds: list[float]
    median_seconds: float
    min_seconds: float
    max_seconds: float
    speedup: float | None = None
    efficiency_pct: float | None = None
    time_saved_pct: float | None = None
    throughput_img_per_s: float
    peak_rss_mb: float
    avg_cpu_normalized_pct: float
    peak_cpu_normalized_pct: float
    all_complete_and_equivalent: bool = True


class BenchmarkReport(BaseModel):
    hardware: dict[str, Any]
    batch_stats: dict[str, Any]
    pipeline: PipelineConfig
    serial_median_seconds: float | None = None
    summaries: list[BenchmarkModeSummary]
    trials: list[BenchmarkTrialRecord]
    worker_spans: list[WorkerSpanRecord] = Field(default_factory=list)
    cpu_normalization_note: str
    ram_unit_note: str
    limitations: list[str]


class JobResponse(BaseModel):
    job_id: str
    batch_id: str | None = None
    mode: JobMode
    status: JobStatus
    requested_workers: int
    actual_workers: int
    worker_cap_reason: str | None = None
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None
    elapsed_seconds: float | None = None
    pool_startup_seconds: float | None = None
    total_items: int
    pending_count: int
    active_count: int
    completed_count: int
    failed_count: int
    cancelled_count: int
    pipeline: PipelineConfig
    items: list[JobItemInfo]
    benchmark_report: BenchmarkReport | None = None
    error: str | None = None
    zip_download_url: str | None = None


class JobSummary(BaseModel):
    job_id: str
    mode: JobMode
    status: JobStatus
    requested_workers: int
    actual_workers: int
    created_at: str
    completed_at: str | None = None
    elapsed_seconds: float | None = None
    total_items: int
    completed_count: int
    failed_count: int
    export_format: str
    step_names: list[str]


class HealthResponse(BaseModel):
    status: str
    python_version: str
    opencv_version: str
    logical_cpus: int
    physical_cores: int | None
    total_ram_mb: float
    available_ram_mb: float
    max_recommended_workers: int
    worker_ram_budget_mb: int
    active_jobs: int
