from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any


SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def assign_distinct_output_filenames(
    original_filenames: list[str],
    export_format: str,
) -> list[str]:
    """Generate deterministic distinct output filenames even when input basenames collide."""
    ext = ".jpg" if export_format.lower() == "jpeg" else ".png"
    seen_counts: dict[str, int] = {}
    outputs: list[str] = []

    for orig in original_filenames:
        stem = Path(orig).stem or "image"
        clean_stem = SAFE_NAME_RE.sub("_", stem).strip("._") or "image"
        key = clean_stem.lower()
        count = seen_counts.get(key, 0) + 1
        seen_counts[key] = count
        if count == 1:
            outputs.append(f"{clean_stem}{ext}")
        else:
            outputs.append(f"{clean_stem}_{count}{ext}")

    return outputs


def build_job_zip(job: dict[str, Any], zip_path: Path) -> Path:
    """Package all successful output images plus manifest.json into a ZIP archive."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = zip_path.with_suffix(".zip.tmp")

    manifest_items = []
    with zipfile.ZipFile(tmp_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in job["items"]:
            entry = {
                "item_id": item["item_id"],
                "order_index": item["order_index"],
                "original_filename": item["original_filename"],
                "output_filename": item["output_filename"],
                "status": item["status"],
                "input_dimensions": (
                    f"{item['input_width']}x{item['input_height']}"
                    if item.get("input_width") and item.get("input_height")
                    else None
                ),
                "output_dimensions": (
                    f"{item['output_width']}x{item['output_height']}"
                    if item.get("output_width") and item.get("output_height")
                    else None
                ),
                "input_bytes": item.get("input_bytes", 0),
                "output_bytes": item.get("output_bytes", 0),
                "worker_pid": item.get("worker_pid"),
                "duration_ms": item.get("duration_ms"),
                "error": item.get("error"),
            }
            manifest_items.append(entry)

            if item["status"] == "completed":
                out_path = Path(item["output_path"])
                if out_path.exists():
                    zf.write(out_path, arcname=f"outputs/{item['output_filename']}")

        manifest = {
            "job_id": job["job_id"],
            "mode": job["mode"],
            "status": job["status"],
            "requested_workers": job["requested_workers"],
            "actual_workers": job["actual_workers"],
            "created_at": job["created_at"],
            "completed_at": job["completed_at"],
            "elapsed_seconds": job["elapsed_seconds"],
            "pipeline": job["pipeline"],
            "items": manifest_items,
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    tmp_zip.replace(zip_path)
    return zip_path
