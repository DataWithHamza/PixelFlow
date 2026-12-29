from __future__ import annotations

import asyncio
import json
import multiprocessing
import shutil
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.benchmark_service import compute_worker_cap, run_benchmark_suite
from app.services.storage import Database, utc_now_iso
from app.services.zip_service import assign_distinct_output_filenames, build_job_zip
from app.workers.image_worker import init_worker, ping_worker, process_single_image


class JobManager:
    """Coordinates job execution outside the FastAPI event loop and manages WebSocket updates."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._lock = threading.Lock()
        self._active_cancels: dict[str, threading.Event] = {}
        self._active_threads: dict[str, threading.Thread] = {}
        self._subscribers: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]]] = {}

    def active_job_count(self) -> int:
        with self._lock:
            return len(self._active_threads)

    def subscribe(
        self, job_id: str, loop: asyncio.AbstractEventLoop
    ) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        with self._lock:
            self._subscribers.setdefault(job_id, set()).add((loop, q))
        return q

    def unsubscribe(
        self,
        job_id: str,
        loop: asyncio.AbstractEventLoop,
        q: asyncio.Queue[dict[str, Any]],
    ) -> None:
        with self._lock:
            subs = self._subscribers.get(job_id)
            if subs:
                subs.discard((loop, q))
                if not subs:
                    self._subscribers.pop(job_id, None)

    def _broadcast(self, job_id: str, payload: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subscribers.get(job_id, set()))
        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(q.put_nowait, payload)
            except RuntimeError:
                pass

    def _broadcast_snapshot(self, job_id: str, extra: dict[str, Any] | None = None) -> None:
        job = self.db.get_job(job_id)
        if job is None:
            return
        msg: dict[str, Any] = {"type": "job_update", "job": self.serialize_job(job)}
        if extra:
            msg.update(extra)
        self._broadcast(job_id, msg)

    def start_job(
        self,
        batch_items: list[dict[str, Any]],
        pipeline: dict[str, Any],
        mode: str,
        requested_workers: int,
        batch_id: str | None = None,
        benchmark_config: dict[str, Any] | None = None,
    ) -> str:
        job_id = uuid.uuid4().hex[:12]
        job_dir = settings.jobs_dir / job_id
        outputs_dir = job_dir / "outputs"
        inputs_dir = job_dir / "inputs"
        outputs_dir.mkdir(parents=True, exist_ok=True)
        inputs_dir.mkdir(parents=True, exist_ok=True)

        export_format = pipeline.get("export", {}).get("format", "png")
        valid_items = [it for it in batch_items if it.get("valid", True)]
        out_names = assign_distinct_output_filenames(
            [it["original_filename"] for it in batch_items],
            export_format,
        )

        if mode == "serial":
            actual_workers = 1
            cap_reason = None
            req_workers = 1
        elif mode == "benchmark":
            req_workers = max((benchmark_config or {}).get("worker_counts", [4]))
            actual_workers, cap_reason = compute_worker_cap(
                req_workers, len(valid_items)
            )
        else:
            req_workers = requested_workers
            actual_workers, cap_reason = compute_worker_cap(
                requested_workers, len(valid_items)
            )

        db_items: list[dict[str, Any]] = []
        for idx, it in enumerate(batch_items):
            out_name = out_names[idx]
            src_path = Path(it["file_path"])
            dst_input = inputs_dir / f"{idx:04d}_{src_path.name}"
            if src_path.exists():
                shutil.copy2(src_path, dst_input)
            is_valid = bool(it.get("valid", True))
            db_items.append(
                {
                    "item_id": it["item_id"],
                    "order_index": idx,
                    "original_filename": it["original_filename"],
                    "output_filename": out_name,
                    "input_path": str(dst_input),
                    "output_path": str(outputs_dir / out_name),
                    "status": "pending" if is_valid else "failed",
                    "input_width": it.get("width"),
                    "input_height": it.get("height"),
                    "input_bytes": it.get("size_bytes", 0),
                    "has_alpha": bool(it.get("has_alpha", False)),
                    "error": it.get("error"),
                }
            )

        self.db.create_job(
            job_id=job_id,
            batch_id=batch_id,
            mode=mode,
            status="queued",
            requested_workers=req_workers,
            actual_workers=actual_workers,
            worker_cap_reason=cap_reason,
            created_at=utc_now_iso(),
            pipeline=pipeline,
            benchmark_config=benchmark_config,
            items=db_items,
        )

        # Mark invalid pre-validated items' error explicitly
        for item in db_items:
            if item["status"] == "failed" and item.get("error"):
                self.db.update_job_item(job_id, item["item_id"], error=item["error"])

        self._launch_worker_thread(job_id)
        return job_id

    def retry_failed_items(self, job_id: str) -> dict[str, Any] | None:
        job = self.db.get_job(job_id)
        if job is None:
            return None
        with self._lock:
            if job_id in self._active_threads:
                raise RuntimeError("Job is currently active and cannot be retried yet.")

        retried = 0
        for item in job["items"]:
            if item["status"] in ("failed", "cancelled"):
                in_path = Path(item["input_path"])
                if in_path.exists():
                    self.db.update_job_item(
                        job_id,
                        item["item_id"],
                        status="pending",
                        error=None,
                        worker_pid=None,
                        started_offset_ms=None,
                        ended_offset_ms=None,
                        duration_ms=None,
                    )
                    retried += 1

        if retried == 0:
            raise ValueError("No failed or cancelled items available to retry.")

        # Remove stale zip if present so next download rebuilds it
        zip_path = settings.jobs_dir / job_id / "results.zip"
        if zip_path.exists():
            zip_path.unlink()

        self.db.update_job(
            job_id,
            status="queued",
            completed_at=None,
            error=None,
        )
        self._launch_worker_thread(job_id)
        updated = self.db.get_job(job_id)
        return self.serialize_job(updated) if updated else None

    def _launch_worker_thread(self, job_id: str) -> None:
        cancel_event = threading.Event()
        thread = threading.Thread(
            target=self._run_job_coordinator,
            args=(job_id, cancel_event),
            daemon=True,
        )
        with self._lock:
            self._active_cancels[job_id] = cancel_event
            self._active_threads[job_id] = thread
        thread.start()

    def cancel_job(self, job_id: str) -> bool:
        job = self.db.get_job(job_id)
        if job is None:
            return False
        with self._lock:
            ev = self._active_cancels.get(job_id)
        if ev is not None:
            ev.set()
            return True
        if job["status"] in ("queued", "running"):
            self.db.update_job(
                job_id,
                status="cancelled",
                completed_at=utc_now_iso(),
            )
            self._broadcast_snapshot(job_id)
            return True
        return False

    def _cleanup_partial_outputs(self, job_id: str) -> None:
        outputs_dir = settings.jobs_dir / job_id / "outputs"
        if outputs_dir.exists():
            shutil.rmtree(outputs_dir, ignore_errors=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
        zip_path = settings.jobs_dir / job_id / "results.zip"
        if zip_path.exists():
            try:
                zip_path.unlink()
            except OSError:
                pass

    def _run_job_coordinator(self, job_id: str, cancel_event: threading.Event) -> None:
        try:
            job = self.db.get_job(job_id)
            if job is None:
                return
            self.db.update_job(job_id, status="running", started_at=utc_now_iso())
            self._broadcast_snapshot(job_id)

            mode = job["mode"]
            pipeline = job["pipeline"]
            steps = pipeline.get("steps", [])
            export_cfg = pipeline.get("export", {})
            export_format = export_cfg.get("format", "png")
            jpeg_quality = int(export_cfg.get("jpeg_quality", 90))
            pending_items = [it for it in job["items"] if it["status"] == "pending"]

            if mode == "benchmark":
                bench_dir = settings.jobs_dir / job_id / "benchmark_trials"
                bench_dir.mkdir(parents=True, exist_ok=True)
                valid_items = [
                    it for it in job["items"] if Path(it["input_path"]).exists() and it["status"] != "failed"
                ]
                if not valid_items:
                    raise ValueError("No valid images available to benchmark.")

                t0 = time.perf_counter()
                report = run_benchmark_suite(
                    items=valid_items,
                    pipeline=pipeline,
                    benchmark_cfg=job.get("benchmark_config") or {},
                    bench_root_dir=bench_dir,
                    cancel_event=cancel_event,
                    progress_cb=lambda payload: self._broadcast(job_id, payload),
                )
                elapsed = time.perf_counter() - t0
                # Also mark items completed by producing outputs from the benchmark's final serial/parallel run or direct write
                for it in pending_items:
                    if cancel_event.is_set():
                        break
                    self.db.update_job_item(job_id, it["item_id"], status="completed")
                self.db.update_job(
                    job_id,
                    status="completed",
                    completed_at=utc_now_iso(),
                    elapsed_seconds=round(elapsed, 4),
                    benchmark_report_json=json.dumps(report),
                )
                self._broadcast_snapshot(job_id)
                return

            # Serial or Parallel batch execution
            pool_startup_s = 0.0
            t_batch_start = time.perf_counter()

            if mode == "serial":
                for it in pending_items:
                    if cancel_event.is_set():
                        break
                    self.db.update_job_item(job_id, it["item_id"], status="active")
                    self._broadcast_snapshot(job_id)
                    task = self._build_task(
                        it, steps, export_format, jpeg_quality, t_batch_start
                    )
                    res = process_single_image(task)
                    self._record_item_result(job_id, res)
                    self._broadcast_snapshot(job_id)
            else:
                actual_workers = max(1, min(job["actual_workers"], max(1, len(pending_items))))
                ctx = multiprocessing.get_context("spawn")
                t_pool0 = time.perf_counter()
                executor = ProcessPoolExecutor(
                    max_workers=actual_workers,
                    mp_context=ctx,
                    initializer=init_worker,
                )
                try:
                    for f in [executor.submit(ping_worker) for _ in range(actual_workers)]:
                        f.result()
                    pool_startup_s = time.perf_counter() - t_pool0
                    t_batch_start = time.perf_counter()

                    queue = list(pending_items)
                    in_flight: dict[Future[dict[str, Any]], dict[str, Any]] = {}

                    def submit_item(it: dict[str, Any]) -> None:
                        self.db.update_job_item(job_id, it["item_id"], status="active")
                        task = self._build_task(
                            it, steps, export_format, jpeg_quality, t_batch_start
                        )
                        in_flight[executor.submit(process_single_image, task)] = it

                    while queue and len(in_flight) < actual_workers and not cancel_event.is_set():
                        submit_item(queue.pop(0))
                    self._broadcast_snapshot(job_id)

                    while in_flight:
                        done, _ = wait(
                            in_flight.keys(), timeout=0.15, return_when=FIRST_COMPLETED
                        )
                        for fut in done:
                            in_flight.pop(fut)
                            res = fut.result()
                            self._record_item_result(job_id, res)
                            if queue and not cancel_event.is_set():
                                submit_item(queue.pop(0))
                        if done:
                            self._broadcast_snapshot(job_id)
                finally:
                    executor.shutdown(wait=True, cancel_futures=True)

            elapsed = time.perf_counter() - t_batch_start

            if cancel_event.is_set():
                latest = self.db.get_job(job_id)
                if latest:
                    for it in latest["items"]:
                        if it["status"] in ("pending", "active", "completed"):
                            self.db.update_job_item(
                                job_id,
                                it["item_id"],
                                status="cancelled",
                                error="Job cancelled by user.",
                            )
                self._cleanup_partial_outputs(job_id)
                self.db.update_job(
                    job_id,
                    status="cancelled",
                    completed_at=utc_now_iso(),
                    elapsed_seconds=round(elapsed, 4),
                    pool_startup_seconds=round(pool_startup_s, 4),
                )
                self._broadcast_snapshot(job_id)
                return

            # Build ZIP archive for completed items
            latest = self.db.get_job(job_id)
            if latest:
                failed_all = all(it["status"] == "failed" for it in latest["items"])
                final_status = "failed" if failed_all and len(latest["items"]) > 0 else "completed"
                self.db.update_job(
                    job_id,
                    status=final_status,
                    completed_at=utc_now_iso(),
                    elapsed_seconds=round(elapsed, 4),
                    pool_startup_seconds=round(pool_startup_s, 4),
                )
                refreshed = self.db.get_job(job_id)
                if refreshed and any(it["status"] == "completed" for it in refreshed["items"]):
                    zip_path = settings.jobs_dir / job_id / "results.zip"
                    build_job_zip(refreshed, zip_path)
                self._broadcast_snapshot(job_id)

        except InterruptedError as exc:
            self._cleanup_partial_outputs(job_id)
            self.db.update_job(
                job_id,
                status="cancelled",
                completed_at=utc_now_iso(),
                error=str(exc),
            )
            self._broadcast_snapshot(job_id)
        except Exception as exc:
            self.db.update_job(
                job_id,
                status="failed",
                completed_at=utc_now_iso(),
                error=str(exc),
            )
            self._broadcast_snapshot(job_id)
        finally:
            with self._lock:
                self._active_cancels.pop(job_id, None)
                self._active_threads.pop(job_id, None)

    def _build_task(
        self,
        it: dict[str, Any],
        steps: list[dict[str, Any]],
        export_format: str,
        jpeg_quality: int,
        origin_perf: float,
    ) -> dict[str, Any]:
        return {
            "item_id": it["item_id"],
            "order_index": it["order_index"],
            "original_filename": it["original_filename"],
            "output_filename": it["output_filename"],
            "input_path": it["input_path"],
            "output_path": it["output_path"],
            "steps": steps,
            "export_format": export_format,
            "jpeg_quality": jpeg_quality,
            "max_pixels": settings.max_image_pixels,
            "max_dimension": settings.max_dimension,
            "origin_perf": origin_perf,
        }

    def _record_item_result(self, job_id: str, res: dict[str, Any]) -> None:
        self.db.update_job_item(
            job_id,
            res["item_id"],
            status=res["status"],
            input_width=res.get("input_width"),
            input_height=res.get("input_height"),
            output_width=res.get("output_width"),
            output_height=res.get("output_height"),
            input_bytes=res.get("input_bytes", 0),
            output_bytes=res.get("output_bytes", 0),
            has_alpha=res.get("has_alpha", False),
            worker_pid=res.get("worker_pid"),
            started_offset_ms=res.get("started_offset_ms"),
            ended_offset_ms=res.get("ended_offset_ms"),
            duration_ms=res.get("duration_ms"),
            error=res.get("error"),
        )

    def serialize_job(self, job: dict[str, Any]) -> dict[str, Any]:
        items = job["items"]
        pending_count = sum(1 for i in items if i["status"] == "pending")
        active_count = sum(1 for i in items if i["status"] == "active")
        completed_count = sum(1 for i in items if i["status"] == "completed")
        failed_count = sum(1 for i in items if i["status"] == "failed")
        cancelled_count = sum(1 for i in items if i["status"] == "cancelled")

        serialized_items = []
        for it in items:
            dl_url = (
                f"/jobs/{job['job_id']}/items/{it['item_id']}/download"
                if it["status"] == "completed" and Path(it["output_path"]).exists()
                else None
            )
            serialized_items.append(
                {
                    "item_id": it["item_id"],
                    "order_index": it["order_index"],
                    "original_filename": it["original_filename"],
                    "output_filename": it["output_filename"],
                    "status": it["status"],
                    "input_width": it.get("input_width"),
                    "input_height": it.get("input_height"),
                    "output_width": it.get("output_width"),
                    "output_height": it.get("output_height"),
                    "input_bytes": it.get("input_bytes", 0),
                    "output_bytes": it.get("output_bytes", 0),
                    "has_alpha": bool(it.get("has_alpha", False)),
                    "worker_pid": it.get("worker_pid"),
                    "started_offset_ms": it.get("started_offset_ms"),
                    "ended_offset_ms": it.get("ended_offset_ms"),
                    "duration_ms": it.get("duration_ms"),
                    "error": it.get("error"),
                    "download_url": dl_url,
                }
            )

        zip_exists = (settings.jobs_dir / job["job_id"] / "results.zip").exists()
        return {
            "job_id": job["job_id"],
            "batch_id": job.get("batch_id"),
            "mode": job["mode"],
            "status": job["status"],
            "requested_workers": job["requested_workers"],
            "actual_workers": job["actual_workers"],
            "worker_cap_reason": job.get("worker_cap_reason"),
            "created_at": job["created_at"],
            "started_at": job.get("started_at"),
            "completed_at": job.get("completed_at"),
            "elapsed_seconds": job.get("elapsed_seconds"),
            "pool_startup_seconds": job.get("pool_startup_seconds"),
            "total_items": len(items),
            "pending_count": pending_count,
            "active_count": active_count,
            "completed_count": completed_count,
            "failed_count": failed_count,
            "cancelled_count": cancelled_count,
            "pipeline": job["pipeline"],
            "items": serialized_items,
            "benchmark_report": job.get("benchmark_report"),
            "error": job.get("error"),
            "zip_download_url": (
                f"/jobs/{job['job_id']}/download"
                if zip_exists or (job["status"] == "completed" and completed_count > 0 and job["mode"] != "benchmark")
                else None
            ),
        }
