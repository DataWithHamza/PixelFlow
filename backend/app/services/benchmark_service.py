from __future__ import annotations

import multiprocessing
import os
import platform
import statistics
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable

import cv2
import psutil

from app.config import settings
from app.workers.image_worker import init_worker, ping_worker, process_single_image


def compute_worker_cap(requested_workers: int, batch_size: int) -> tuple[int, str | None]:
    """Cap worker pool size by logical CPUs, batch size, and documented RAM budget."""
    logical_cpus = os.cpu_count() or 1
    avail_ram_mb = psutil.virtual_memory().available / (1024.0 * 1024.0)
    ram_budget = max(1, settings.worker_ram_mb)
    max_by_ram = max(1, int(avail_ram_mb // ram_budget))
    effective_batch = max(1, batch_size)

    actual = min(requested_workers, logical_cpus, effective_batch, max_by_ram)
    actual = max(1, actual)

    reasons: list[str] = []
    if actual < requested_workers:
        if actual == effective_batch and effective_batch < requested_workers:
            reasons.append(f"batch size ({effective_batch})")
        if actual == logical_cpus and logical_cpus < requested_workers:
            reasons.append(f"logical CPUs ({logical_cpus})")
        if actual == max_by_ram and max_by_ram < requested_workers:
            reasons.append(
                f"available RAM ({avail_ram_mb:.0f} MB / {ram_budget} MB per worker)"
            )
    cap_reason = f"Capped from {requested_workers} to {actual} by {', '.join(reasons)}" if reasons else None
    return actual, cap_reason


class ResourceSampler:
    """Samples backend and child worker CPU% and RSS RAM during a benchmark trial."""

    def __init__(self, interval_s: float = 0.05) -> None:
        self.interval_s = interval_s
        self.logical_cpus = max(1, os.cpu_count() or 1)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._root_proc = psutil.Process(os.getpid())
        self._tracked: dict[int, psutil.Process] = {}
        self.rss_samples_mb: list[float] = []
        self.cpu_raw_samples_pct: list[float] = []
        self.cpu_norm_samples_pct: list[float] = []

    def _prime_processes(self) -> None:
        procs = [self._root_proc]
        try:
            procs.extend(self._root_proc.children(recursive=True))
        except psutil.Error:
            pass
        for p in procs:
            if p.pid not in self._tracked:
                try:
                    p.cpu_percent(interval=None)
                    self._tracked[p.pid] = p
                except psutil.Error:
                    pass

    def _sample_once(self) -> None:
        procs = [self._root_proc]
        try:
            procs.extend(self._root_proc.children(recursive=True))
        except psutil.Error:
            pass

        total_rss_bytes = 0
        total_cpu_pct = 0.0
        for p in procs:
            try:
                tracked = self._tracked.get(p.pid)
                if tracked is None:
                    p.cpu_percent(interval=None)
                    self._tracked[p.pid] = p
                    tracked = p
                total_cpu_pct += tracked.cpu_percent(interval=None)
                total_rss_bytes += tracked.memory_info().rss
            except psutil.Error:
                continue

        rss_mb = total_rss_bytes / (1024.0 * 1024.0)
        norm_cpu = min(100.0, total_cpu_pct / self.logical_cpus)
        self.rss_samples_mb.append(rss_mb)
        self.cpu_raw_samples_pct.append(total_cpu_pct)
        self.cpu_norm_samples_pct.append(norm_cpu)

    def _loop(self) -> None:
        self._prime_processes()
        while not self._stop_event.wait(self.interval_s):
            self._sample_once()
        self._sample_once()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> dict[str, float]:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        peak_rss = max(self.rss_samples_mb) if self.rss_samples_mb else 0.0
        avg_cpu_raw = (
            statistics.mean(self.cpu_raw_samples_pct) if self.cpu_raw_samples_pct else 0.0
        )
        avg_cpu_norm = (
            statistics.mean(self.cpu_norm_samples_pct) if self.cpu_norm_samples_pct else 0.0
        )
        peak_cpu_norm = (
            max(self.cpu_norm_samples_pct) if self.cpu_norm_samples_pct else 0.0
        )
        return {
            "peak_rss_mb": round(peak_rss, 2),
            "avg_cpu_raw_pct": round(avg_cpu_raw, 2),
            "avg_cpu_normalized_pct": round(avg_cpu_norm, 2),
            "peak_cpu_normalized_pct": round(peak_cpu_norm, 2),
        }


def _run_serial_trial(
    items: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    export_format: str,
    jpeg_quality: int,
    out_dir: Path,
    cancel_event: threading.Event,
) -> tuple[float, list[dict[str, Any]]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    origin = time.perf_counter()
    for item in items:
        if cancel_event.is_set():
            break
        task = {
            "item_id": item["item_id"],
            "order_index": item["order_index"],
            "original_filename": item["original_filename"],
            "output_filename": item["output_filename"],
            "input_path": item["input_path"],
            "output_path": str(out_dir / item["output_filename"]),
            "steps": steps,
            "export_format": export_format,
            "jpeg_quality": jpeg_quality,
            "max_pixels": settings.max_image_pixels,
            "max_dimension": settings.max_dimension,
            "origin_perf": origin,
        }
        results.append(process_single_image(task))
    elapsed = time.perf_counter() - origin
    return elapsed, results


def _run_parallel_trial(
    executor: ProcessPoolExecutor,
    actual_workers: int,
    items: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    export_format: str,
    jpeg_quality: int,
    out_dir: Path,
    cancel_event: threading.Event,
) -> tuple[float, list[dict[str, Any]]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    pending = list(items)
    in_flight: dict[Future[dict[str, Any]], dict[str, Any]] = {}

    origin = time.perf_counter()

    def submit_next() -> None:
        item = pending.pop(0)
        task = {
            "item_id": item["item_id"],
            "order_index": item["order_index"],
            "original_filename": item["original_filename"],
            "output_filename": item["output_filename"],
            "input_path": item["input_path"],
            "output_path": str(out_dir / item["output_filename"]),
            "steps": steps,
            "export_format": export_format,
            "jpeg_quality": jpeg_quality,
            "max_pixels": settings.max_image_pixels,
            "max_dimension": settings.max_dimension,
            "origin_perf": origin,
        }
        fut = executor.submit(process_single_image, task)
        in_flight[fut] = item

    while pending and len(in_flight) < actual_workers and not cancel_event.is_set():
        submit_next()

    while in_flight:
        done, _ = wait(in_flight.keys(), timeout=0.1, return_when=FIRST_COMPLETED)
        for fut in done:
            in_flight.pop(fut)
            results.append(fut.result())
            if pending and not cancel_event.is_set():
                submit_next()
        if cancel_event.is_set() and not done:
            continue

    elapsed = time.perf_counter() - origin
    results.sort(key=lambda r: r["order_index"])
    return elapsed, results


def run_benchmark_suite(
    items: list[dict[str, Any]],
    pipeline: dict[str, Any],
    benchmark_cfg: dict[str, Any],
    bench_root_dir: Path,
    cancel_event: threading.Event,
    progress_cb: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run serial baseline + parallel pool trials with warmup and alternating order."""
    steps = pipeline.get("steps", [])
    export_cfg = pipeline.get("export", {})
    export_format = export_cfg.get("format", "png")
    jpeg_quality = int(export_cfg.get("jpeg_quality", 90))
    worker_counts: list[int] = benchmark_cfg.get("worker_counts", [1, 2, 4, 8])
    num_trials = int(benchmark_cfg.get("trials", 3))
    do_warmup = bool(benchmark_cfg.get("warmup", True))

    batch_size = len(items)
    logical_cpus = os.cpu_count() or 1
    physical_cores = psutil.cpu_count(logical=False)
    vm = psutil.virtual_memory()

    # Build mode specs: serial baseline + requested parallel pool sizes
    mode_specs: list[dict[str, Any]] = [
        {
            "key": "serial",
            "mode": "serial",
            "requested_workers": 1,
            "actual_workers": 1,
            "cap_reason": None,
        }
    ]
    for req_w in worker_counts:
        actual_w, cap_reason = compute_worker_cap(req_w, batch_size)
        mode_specs.append(
            {
                "key": f"parallel_{req_w}",
                "mode": "parallel",
                "requested_workers": req_w,
                "actual_workers": actual_w,
                "cap_reason": cap_reason,
            }
        )

    executors: dict[int, ProcessPoolExecutor] = {}
    pool_startups: dict[int, float] = {}
    ctx = multiprocessing.get_context("spawn")

    trials_records: list[dict[str, Any]] = []
    worker_spans: list[dict[str, Any]] = []
    baseline_signatures: list[tuple[str, int | None, int | None]] | None = None

    total_steps_est = len(mode_specs) * (num_trials + (1 if do_warmup else 0))
    completed_steps = 0

    def emit(msg: str) -> None:
        if progress_cb is not None:
            progress_cb(
                {
                    "type": "benchmark_progress",
                    "message": msg,
                    "completed_steps": completed_steps,
                    "total_steps": total_steps_est,
                }
            )

    try:
        # Instantiate and warm-spawn unique parallel pools once; measure startup separately
        unique_actual_pools = sorted(
            {m["actual_workers"] for m in mode_specs if m["mode"] == "parallel"}
        )
        for p in unique_actual_pools:
            if cancel_event.is_set():
                raise InterruptedError("Benchmark cancelled during pool startup.")
            emit(f"Starting process pool (p={p})...")
            t_start = time.perf_counter()
            ex = ProcessPoolExecutor(
                max_workers=p,
                mp_context=ctx,
                initializer=init_worker,
            )
            futs = [ex.submit(ping_worker) for _ in range(p)]
            for f in futs:
                f.result()
            pool_startups[p] = round(time.perf_counter() - t_start, 4)
            executors[p] = ex

        # Warmup phase (excluded from measured medians)
        if do_warmup:
            for spec in mode_specs:
                if cancel_event.is_set():
                    raise InterruptedError("Benchmark cancelled during warmup.")
                emit(f"Warmup run: {spec['key']} (actual={spec['actual_workers']})")
                out_dir = bench_root_dir / f"warmup_{spec['key']}"
                if spec["mode"] == "serial":
                    elapsed, res = _run_serial_trial(
                        items, steps, export_format, jpeg_quality, out_dir, cancel_event
                    )
                else:
                    ex = executors[spec["actual_workers"]]
                    elapsed, res = _run_parallel_trial(
                        ex,
                        spec["actual_workers"],
                        items,
                        steps,
                        export_format,
                        jpeg_quality,
                        out_dir,
                        cancel_event,
                    )
                succ = sum(1 for r in res if r["status"] == "completed")
                fail = len(res) - succ
                trials_records.append(
                    {
                        "mode": spec["mode"],
                        "requested_workers": spec["requested_workers"],
                        "actual_workers": spec["actual_workers"],
                        "trial_index": 0,
                        "is_warmup": True,
                        "elapsed_seconds": round(elapsed, 6),
                        "pool_startup_seconds": (
                            pool_startups.get(spec["actual_workers"], 0.0)
                            if spec["mode"] == "parallel"
                            else 0.0
                        ),
                        "successful_images": succ,
                        "failed_images": fail,
                        "equivalent_outputs": fail == 0 and succ == batch_size,
                        "throughput_img_per_s": round(succ / elapsed, 3) if elapsed > 0 else 0.0,
                        "peak_rss_mb": 0.0,
                        "avg_cpu_normalized_pct": 0.0,
                        "peak_cpu_normalized_pct": 0.0,
                        "avg_cpu_raw_pct": 0.0,
                        "cap_reason": spec["cap_reason"],
                    }
                )
                completed_steps += 1

        # Measured trials in alternating order across rounds
        for trial_idx in range(1, num_trials + 1):
            round_specs = mode_specs if trial_idx % 2 == 1 else list(reversed(mode_specs))
            for spec in round_specs:
                if cancel_event.is_set():
                    raise InterruptedError("Benchmark cancelled during measured trials.")
                emit(
                    f"Measured trial {trial_idx}/{num_trials}: {spec['mode']} (p={spec['actual_workers']})"
                )
                out_dir = bench_root_dir / f"trial_{trial_idx}_{spec['key']}"
                sampler = ResourceSampler(interval_s=0.05)
                sampler.start()
                if spec["mode"] == "serial":
                    elapsed, res = _run_serial_trial(
                        items, steps, export_format, jpeg_quality, out_dir, cancel_event
                    )
                else:
                    ex = executors[spec["actual_workers"]]
                    elapsed, res = _run_parallel_trial(
                        ex,
                        spec["actual_workers"],
                        items,
                        steps,
                        export_format,
                        jpeg_quality,
                        out_dir,
                        cancel_event,
                    )
                metrics = sampler.stop()

                succ = sum(1 for r in res if r["status"] == "completed")
                fail = len(res) - succ
                sigs = [
                    (
                        r["output_filename"],
                        r.get("output_width"),
                        r.get("output_height"),
                    )
                    for r in sorted(res, key=lambda x: x["order_index"])
                ]
                if spec["mode"] == "serial" and baseline_signatures is None and fail == 0:
                    baseline_signatures = sigs

                equivalent = (
                    fail == 0
                    and succ == batch_size
                    and (baseline_signatures is None or sigs == baseline_signatures)
                )

                trials_records.append(
                    {
                        "mode": spec["mode"],
                        "requested_workers": spec["requested_workers"],
                        "actual_workers": spec["actual_workers"],
                        "trial_index": trial_idx,
                        "is_warmup": False,
                        "elapsed_seconds": round(elapsed, 6),
                        "pool_startup_seconds": (
                            pool_startups.get(spec["actual_workers"], 0.0)
                            if spec["mode"] == "parallel"
                            else 0.0
                        ),
                        "successful_images": succ,
                        "failed_images": fail,
                        "equivalent_outputs": equivalent,
                        "throughput_img_per_s": round(succ / elapsed, 3) if elapsed > 0 else 0.0,
                        "peak_rss_mb": metrics["peak_rss_mb"],
                        "avg_cpu_normalized_pct": metrics["avg_cpu_normalized_pct"],
                        "peak_cpu_normalized_pct": metrics["peak_cpu_normalized_pct"],
                        "avg_cpu_raw_pct": metrics["avg_cpu_raw_pct"],
                        "cap_reason": spec["cap_reason"],
                    }
                )

                # Capture worker spans from trial 1 (and last trial for largest pool) for Gantt chart
                if trial_idx == 1:
                    for r in res:
                        if r.get("worker_pid") is not None:
                            worker_spans.append(
                                {
                                    "mode": spec["mode"],
                                    "actual_workers": spec["actual_workers"],
                                    "trial_index": trial_idx,
                                    "item_id": r["item_id"],
                                    "order_index": r["order_index"],
                                    "original_filename": r["original_filename"],
                                    "worker_pid": r["worker_pid"],
                                    "start_offset_ms": r.get("started_offset_ms") or 0.0,
                                    "end_offset_ms": r.get("ended_offset_ms") or 0.0,
                                    "duration_ms": r.get("duration_ms") or 0.0,
                                }
                            )
                completed_steps += 1

    finally:
        for ex in executors.values():
            ex.shutdown(wait=True, cancel_futures=True)

    # Compute summaries using median measured seconds
    measured = [t for t in trials_records if not t["is_warmup"]]
    serial_trials = [t for t in measured if t["mode"] == "serial"]
    serial_valid = all(t["equivalent_outputs"] for t in serial_trials) and len(serial_trials) > 0
    ts_median = (
        statistics.median([t["elapsed_seconds"] for t in serial_trials])
        if serial_trials
        else None
    )

    summaries: list[dict[str, Any]] = []
    for spec in mode_specs:
        mode_trials = [
            t
            for t in measured
            if t["mode"] == spec["mode"] and t["requested_workers"] == spec["requested_workers"]
        ]
        times = [t["elapsed_seconds"] for t in mode_trials]
        tp_median = statistics.median(times) if times else 0.0
        all_ok = serial_valid and all(t["equivalent_outputs"] for t in mode_trials) and len(mode_trials) > 0
        p_actual = spec["actual_workers"]

        speedup = None
        efficiency_pct = None
        time_saved_pct = None
        if all_ok and ts_median and ts_median > 0 and tp_median > 0 and p_actual > 0:
            if spec["mode"] == "serial":
                speedup = 1.0
                efficiency_pct = 100.0
                time_saved_pct = 0.0
            else:
                speedup = round(ts_median / tp_median, 4)
                efficiency_pct = round(100.0 * ts_median / (p_actual * tp_median), 2)
                time_saved_pct = round(100.0 * (ts_median - tp_median) / ts_median, 2)

        avg_succ = (
            statistics.mean([t["successful_images"] for t in mode_trials])
            if mode_trials
            else 0.0
        )
        summaries.append(
            {
                "mode": spec["mode"],
                "requested_workers": spec["requested_workers"],
                "actual_workers": p_actual,
                "cap_reason": spec["cap_reason"],
                "pool_startup_seconds": (
                    pool_startups.get(p_actual, 0.0) if spec["mode"] == "parallel" else 0.0
                ),
                "trial_seconds": times,
                "median_seconds": round(tp_median, 6),
                "min_seconds": round(min(times), 6) if times else 0.0,
                "max_seconds": round(max(times), 6) if times else 0.0,
                "speedup": speedup,
                "efficiency_pct": efficiency_pct,
                "time_saved_pct": time_saved_pct,
                "throughput_img_per_s": round(avg_succ / tp_median, 3) if tp_median > 0 else 0.0,
                "peak_rss_mb": round(
                    max((t["peak_rss_mb"] for t in mode_trials), default=0.0), 2
                ),
                "avg_cpu_normalized_pct": round(
                    statistics.mean([t["avg_cpu_normalized_pct"] for t in mode_trials])
                    if mode_trials
                    else 0.0,
                    2,
                ),
                "peak_cpu_normalized_pct": round(
                    max((t["peak_cpu_normalized_pct"] for t in mode_trials), default=0.0),
                    2,
                ),
                "all_complete_and_equivalent": all_ok,
            }
        )

    total_input_bytes = sum(it.get("input_bytes", 0) for it in items)
    resolutions = sorted(
        {
            f"{it.get('input_width')}x{it.get('input_height')}"
            for it in items
            if it.get("input_width") and it.get("input_height")
        }
    )

    return {
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor() or "Unknown CPU",
            "python_version": platform.python_version(),
            "opencv_version": cv2.__version__,
            "logical_cpus": logical_cpus,
            "physical_cores": physical_cores,
            "total_ram_mb": round(vm.total / (1024.0 * 1024.0), 1),
            "available_ram_mb": round(vm.available / (1024.0 * 1024.0), 1),
            "worker_ram_budget_mb": settings.worker_ram_mb,
        },
        "batch_stats": {
            "image_count": batch_size,
            "total_input_bytes": total_input_bytes,
            "resolutions": resolutions,
            "export_format": export_format,
            "trials_per_mode": num_trials,
            "warmup_included": do_warmup,
        },
        "pipeline": pipeline,
        "serial_median_seconds": round(ts_median, 6) if ts_median is not None else None,
        "summaries": summaries,
        "trials": trials_records,
        "worker_spans": worker_spans,
        "cpu_normalization_note": (
            f"Normalized CPU% = sum of backend + worker process CPU% divided by {logical_cpus} logical CPUs "
            "(0-100% system-wide scale). Raw CPU% can reach up to N * 100% across N logical CPUs."
        ),
        "ram_unit_note": "Peak RSS RAM is measured in MiB (bytes / 1,048,576) summed across coordinator and active worker processes.",
        "limitations": [
            "All workers run on a single shared Windows laptop sharing CPU caches, memory bandwidth, and local SSD I/O.",
            "Windows uses 'spawn' rather than 'fork', so process startup incurs a one-time spawn and module-import cost (reported separately).",
            "High-resolution images or cheap pipelines (e.g., grayscale only) may become I/O-bound or IPC-bound at higher worker counts.",
            "OS background tasks and thermal boost behavior can introduce trial-to-trial variance; alternating trial order and medians mitigate drift.",
        ],
    }
