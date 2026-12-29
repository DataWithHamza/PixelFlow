from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import platform
import shutil
import uuid
from pathlib import Path
from typing import Any

import cv2
import psutil
from fastapi import (
    APIRouter,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ValidationError

from app.config import settings
from app.models import (
    BatchUploadResponse,
    BenchmarkConfig,
    HealthResponse,
    JobCreateFromBatchRequest,
    JobMode,
    JobResponse,
    JobSummary,
    PipelineConfig,
)
from app.services.benchmark_service import compute_worker_cap
from app.services.preview_service import generate_live_preview, render_thumbnail_png
from app.services.storage import utc_now_iso
from app.services.zip_service import assign_distinct_output_filenames, build_job_zip
from app.workers.image_worker import inspect_image_file

router = APIRouter()


class PreviewRequest(BaseModel):
    batch_id: str
    item_id: str
    pipeline: PipelineConfig


def _get_services(request: Request) -> tuple[Any, Any]:
    return request.app.state.db, request.app.state.job_manager


async def _ingest_upload_files(
    files: list[UploadFile],
    export_format: str = "png",
) -> tuple[str, str, list[dict[str, Any]]]:
    if not files:
        raise HTTPException(status_code=400, detail="At least one image file is required.")

    batch_id = uuid.uuid4().hex[:12]
    batch_dir = settings.uploads_dir / batch_id
    originals_dir = batch_dir / "originals"
    thumbs_dir = batch_dir / "thumbnails"
    originals_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    raw_names = [Path(f.filename or f"image_{i+1}").name for i, f in enumerate(files)]
    out_names = assign_distinct_output_filenames(raw_names, export_format)
    items: list[dict[str, Any]] = []

    for idx, upload in enumerate(files):
        orig_name = raw_names[idx]
        item_id = f"item_{idx + 1:04d}_{uuid.uuid4().hex[:6]}"
        ext = Path(orig_name).suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
            ext = ".bin"
        stored_path = originals_dir / f"{item_id}{ext}"

        written = 0
        try:
            with stored_path.open("wb") as f:
                while chunk := await upload.read(1024 * 1024):
                    written += len(chunk)
                    total_bytes += len(chunk)
                    if total_bytes > settings.max_batch_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=f"Batch total exceeds limit ({settings.max_batch_bytes // (1024 * 1024)} MB).",
                        )
                    f.write(chunk)
        except HTTPException:
            shutil.rmtree(batch_dir, ignore_errors=True)
            raise
        finally:
            await upload.close()

        meta = inspect_image_file(
            stored_path,
            max_file_bytes=settings.max_file_bytes,
            max_pixels=settings.max_image_pixels,
            max_dimension=settings.max_dimension,
        )
        thumb_path = thumbs_dir / f"{item_id}.png"
        thumb_url: str | None = None
        if meta["valid"]:
            try:
                render_thumbnail_png(stored_path, thumb_path)
                thumb_url = f"/batches/{batch_id}/items/{item_id}/thumbnail"
            except Exception as exc:
                meta["valid"] = False
                meta["error"] = f"Thumbnail decode failed: {exc}"

        items.append(
            {
                "item_id": item_id,
                "order_index": idx,
                "original_filename": orig_name,
                "output_filename": out_names[idx],
                "file_path": str(stored_path),
                "format": meta.get("format"),
                "width": meta.get("width"),
                "height": meta.get("height"),
                "size_bytes": meta["size_bytes"],
                "has_alpha": bool(meta.get("has_alpha", False)),
                "exif_rotated": bool(meta.get("exif_rotated", False)),
                "valid": bool(meta["valid"]),
                "error": meta.get("error"),
                "thumbnail_url": thumb_url,
            }
        )

    return batch_id, utc_now_iso(), items


@router.get("/health", response_model=HealthResponse)
async def get_health(request: Request) -> HealthResponse:
    _, job_manager = _get_services(request)
    logical_cpus = os.cpu_count() or 1
    physical_cores = psutil.cpu_count(logical=False)
    vm = psutil.virtual_memory()
    max_rec, _ = compute_worker_cap(logical_cpus, logical_cpus)
    return HealthResponse(
        status="ok",
        python_version=platform.python_version(),
        opencv_version=cv2.__version__,
        logical_cpus=logical_cpus,
        physical_cores=physical_cores,
        total_ram_mb=round(vm.total / (1024.0 * 1024.0), 1),
        available_ram_mb=round(vm.available / (1024.0 * 1024.0), 1),
        max_recommended_workers=max_rec,
        worker_ram_budget_mb=settings.worker_ram_mb,
        active_jobs=job_manager.active_job_count(),
    )


@router.post("/batches", response_model=BatchUploadResponse)
async def upload_batch(request: Request) -> BatchUploadResponse:
    db, _ = _get_services(request)
    form = await request.form()
    files = [v for v in form.getlist("files") if hasattr(v, "read")]
    if not files:
        # Also support field name 'file'
        files = [v for v in form.getlist("file") if hasattr(v, "read")]

    batch_id, created_at, items = await _ingest_upload_files(files)
    db.save_batch(batch_id, created_at, items)

    valid_count = sum(1 for it in items if it["valid"])
    return BatchUploadResponse(
        batch_id=batch_id,
        created_at=created_at,
        total_files=len(items),
        valid_files=valid_count,
        invalid_files=len(items) - valid_count,
        items=[
            {
                k: it[k]
                for k in (
                    "item_id",
                    "order_index",
                    "original_filename",
                    "output_filename",
                    "format",
                    "width",
                    "height",
                    "size_bytes",
                    "has_alpha",
                    "exif_rotated",
                    "valid",
                    "error",
                    "thumbnail_url",
                )
            }
            for it in items
        ],
    )


@router.get("/batches/{batch_id}/items/{item_id}/thumbnail")
async def get_thumbnail(request: Request, batch_id: str, item_id: str) -> FileResponse:
    thumb_path = settings.uploads_dir / batch_id / "thumbnails" / f"{item_id}.png"
    if not thumb_path.exists():
        raise HTTPException(status_code=404, detail="Thumbnail not found.")
    return FileResponse(thumb_path, media_type="image/png")


@router.post("/preview")
async def create_preview(request: Request, payload: PreviewRequest) -> JSONResponse:
    db, _ = _get_services(request)
    batch = db.get_batch(payload.batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found.")

    target = next((it for it in batch["items"] if it["item_id"] == payload.item_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Image item not found in batch.")
    if not target.get("valid", False):
        raise HTTPException(status_code=400, detail=target.get("error") or "Invalid image.")

    input_path = Path(target["file_path"])
    if not input_path.exists():
        raise HTTPException(status_code=404, detail="Original uploaded file no longer exists.")

    result = await asyncio.to_thread(
        generate_live_preview,
        input_path,
        [s.model_dump() for s in payload.pipeline.steps],
        payload.pipeline.export.format,
        payload.pipeline.export.jpeg_quality,
    )
    return JSONResponse(result)


@router.post("/jobs", status_code=202, response_model=JobResponse)
async def create_job(request: Request) -> JobResponse:
    db, job_manager = _get_services(request)
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/json" in content_type:
        try:
            raw_body = await request.json()
            req = JobCreateFromBatchRequest.model_validate(raw_body)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=json.loads(exc.json()))
        batch = db.get_batch(req.batch_id)
        if batch is None:
            raise HTTPException(status_code=404, detail="Batch not found.")
        items = batch["items"]
        if not any(it.get("valid", True) for it in items):
            raise HTTPException(status_code=400, detail="Batch contains no valid images.")

        job_id = job_manager.start_job(
            batch_items=items,
            pipeline=req.pipeline.model_dump(),
            mode=req.mode,
            requested_workers=req.workers,
            batch_id=req.batch_id,
            benchmark_config=req.benchmark.model_dump() if req.benchmark else None,
        )
    elif "multipart/form-data" in content_type:
        form = await request.form()
        files = [v for v in form.getlist("files") if hasattr(v, "read")]
        if not files:
            files = [v for v in form.getlist("file") if hasattr(v, "read")]
        mode_raw = str(form.get("mode", "parallel"))
        if mode_raw not in ("serial", "parallel", "benchmark"):
            raise HTTPException(status_code=422, detail="Invalid mode.")
        mode: JobMode = mode_raw  # type: ignore[assignment]
        try:
            workers = int(form.get("workers", 4))
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="workers must be an integer.")
        if workers < 1 or workers > 64:
            raise HTTPException(status_code=422, detail="workers must be between 1 and 64.")

        pipeline_raw = form.get("pipeline")
        try:
            pipeline_obj = (
                PipelineConfig.model_validate_json(str(pipeline_raw))
                if pipeline_raw
                else PipelineConfig()
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=json.loads(exc.json()))

        bench_raw = form.get("benchmark")
        bench_obj: BenchmarkConfig | None = None
        if bench_raw:
            try:
                bench_obj = BenchmarkConfig.model_validate_json(str(bench_raw))
            except ValidationError as exc:
                raise HTTPException(status_code=422, detail=json.loads(exc.json()))

        batch_id, created_at, items = await _ingest_upload_files(
            files, pipeline_obj.export.format
        )
        db.save_batch(batch_id, created_at, items)
        if not any(it.get("valid", True) for it in items):
            raise HTTPException(status_code=400, detail="No valid images in upload.")

        job_id = job_manager.start_job(
            batch_items=items,
            pipeline=pipeline_obj.model_dump(),
            mode=mode,
            requested_workers=workers,
            batch_id=batch_id,
            benchmark_config=bench_obj.model_dump() if bench_obj else None,
        )
    else:
        raise HTTPException(
            status_code=415,
            detail="Content-Type must be application/json or multipart/form-data.",
        )

    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=500, detail="Failed to create job.")
    return JobResponse.model_validate(job_manager.serialize_job(job))


@router.get("/jobs", response_model=list[JobSummary])
async def list_jobs(request: Request) -> list[JobSummary]:
    db, _ = _get_services(request)
    return [JobSummary.model_validate(j) for j in db.list_jobs()]


@router.get("/jobs/{job_id}", response_model=JobResponse)
async def get_job(request: Request, job_id: str) -> JobResponse:
    db, job_manager = _get_services(request)
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JobResponse.model_validate(job_manager.serialize_job(job))


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(request: Request, job_id: str) -> JSONResponse:
    db, job_manager = _get_services(request)
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    accepted = job_manager.cancel_job(job_id)
    return JSONResponse({"job_id": job_id, "cancel_requested": accepted})


@router.post("/jobs/{job_id}/retry", response_model=JobResponse)
async def retry_job(request: Request, job_id: str) -> JobResponse:
    _, job_manager = _get_services(request)
    try:
        res = job_manager.retry_failed_items(job_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if res is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JobResponse.model_validate(res)


@router.get("/jobs/{job_id}/download")
async def download_job_zip(request: Request, job_id: str) -> FileResponse:
    db, _ = _get_services(request)
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job["status"] in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Job is still running.")

    completed = [it for it in job["items"] if it["status"] == "completed"]
    if not completed:
        raise HTTPException(status_code=400, detail="No completed outputs available to package.")

    zip_path = settings.jobs_dir / job_id / "results.zip"
    if not zip_path.exists():
        await asyncio.to_thread(build_job_zip, job, zip_path)

    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"pixelflow_{job_id}.zip",
    )


@router.get("/jobs/{job_id}/items/{item_id}/download")
async def download_single_item(request: Request, job_id: str, item_id: str) -> FileResponse:
    db, _ = _get_services(request)
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    item = next((it for it in job["items"] if it["item_id"] == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Job item not found.")
    if item["status"] != "completed":
        raise HTTPException(status_code=400, detail=f"Item status is '{item['status']}'.")

    out_path = Path(item["output_path"])
    if not out_path.exists():
        raise HTTPException(status_code=404, detail="Output file missing on disk.")

    media_type = (
        "image/jpeg"
        if out_path.suffix.lower() in (".jpg", ".jpeg")
        else "image/png"
    )
    return FileResponse(out_path, media_type=media_type, filename=item["output_filename"])


@router.get("/jobs/{job_id}/benchmark/csv")
async def download_benchmark_csv(request: Request, job_id: str) -> Response:
    db, _ = _get_services(request)
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    report = job.get("benchmark_report")
    if not report:
        raise HTTPException(status_code=404, detail="Benchmark report not found for this job.")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "mode",
            "requested_workers",
            "actual_workers",
            "trial_index",
            "is_warmup",
            "elapsed_seconds",
            "pool_startup_seconds",
            "successful_images",
            "failed_images",
            "equivalent_outputs",
            "throughput_img_per_s",
            "peak_rss_mb",
            "avg_cpu_normalized_pct",
            "peak_cpu_normalized_pct",
            "avg_cpu_raw_pct",
            "cap_reason",
        ]
    )
    for t in report.get("trials", []):
        writer.writerow(
            [
                t["mode"],
                t["requested_workers"],
                t["actual_workers"],
                t["trial_index"],
                t["is_warmup"],
                t["elapsed_seconds"],
                t["pool_startup_seconds"],
                t["successful_images"],
                t["failed_images"],
                t["equivalent_outputs"],
                t["throughput_img_per_s"],
                t["peak_rss_mb"],
                t["avg_cpu_normalized_pct"],
                t["peak_cpu_normalized_pct"],
                t["avg_cpu_raw_pct"],
                t.get("cap_reason") or "",
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="pixelflow_benchmark_{job_id}.csv"'},
    )


@router.delete("/jobs/{job_id}")
async def delete_job(request: Request, job_id: str) -> JSONResponse:
    db, job_manager = _get_services(request)
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job["status"] in ("queued", "running"):
        job_manager.cancel_job(job_id)
    deleted = db.delete_job(job_id)
    return JSONResponse({"job_id": job_id, "deleted": deleted})


@router.websocket("/ws/jobs/{job_id}")
async def job_websocket(websocket: WebSocket, job_id: str) -> None:
    db = websocket.app.state.db
    job_manager = websocket.app.state.job_manager

    job = db.get_job(job_id)
    if job is None:
        await websocket.close(code=4404)
        return

    await websocket.accept()
    loop = asyncio.get_running_loop()
    queue = job_manager.subscribe(job_id, loop)
    try:
        # Send immediate initial state
        await websocket.send_json(
            {"type": "job_update", "job": job_manager.serialize_job(job)}
        )
        while True:
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                await websocket.send_json(msg)
                if msg.get("type") == "job_update" and msg["job"]["status"] in (
                    "completed",
                    "failed",
                    "cancelled",
                    "interrupted",
                ):
                    break
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        pass
    finally:
        job_manager.unsubscribe(job_id, loop, queue)
