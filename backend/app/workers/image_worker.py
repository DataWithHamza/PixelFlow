from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_PIL_FORMATS = {"JPEG", "PNG", "WEBP"}
EXIF_ORIENTATION_TAG = 274


def init_worker() -> None:
    """Initialize a spawned worker process with single-threaded OpenCV/BLAS."""
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    cv2.setNumThreads(1)


def ping_worker() -> int:
    """No-op barrier to ensure a worker process has spawned and initialized."""
    init_worker()
    return os.getpid()


def apply_exif_orientation(pil_img: Image.Image) -> tuple[Image.Image, bool]:
    """Apply EXIF orientation once before processing; return (image, was_rotated)."""
    orientation = 1
    try:
        exif = pil_img.getexif()
        if exif:
            orientation = int(exif.get(EXIF_ORIENTATION_TAG, 1))
    except Exception:
        orientation = 1
    transposed = ImageOps.exif_transpose(pil_img)
    return transposed, orientation not in (0, 1)


def pil_to_bgr_and_alpha(pil_img: Image.Image) -> tuple[np.ndarray, np.ndarray | None]:
    """Explicitly convert PIL image to OpenCV BGR uint8 array and optional alpha channel."""
    has_alpha = (
        pil_img.mode in ("RGBA", "LA")
        or (pil_img.mode == "P" and "transparency" in pil_img.info)
    )
    if has_alpha:
        rgba = pil_img.convert("RGBA")
        arr = np.asarray(rgba, dtype=np.uint8)
        rgb = arr[:, :, :3]
        alpha = arr[:, :, 3].copy()
    else:
        rgb_img = pil_img.convert("RGB")
        rgb = np.asarray(rgb_img, dtype=np.uint8)
        alpha = None

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    return bgr, alpha


def bgr_and_alpha_to_pil(
    bgr: np.ndarray,
    alpha: np.ndarray | None,
    export_format: str,
) -> Image.Image:
    """Convert OpenCV BGR + optional alpha back to PIL Image for PNG or JPEG export.

    For JPEG (which does not support transparency), transparent pixels are alpha-composited
    over a solid white (#FFFFFF) background: out = rgb * (alpha / 255) + 255 * (1 - alpha / 255).
    """
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    fmt = export_format.lower()
    if fmt == "png":
        if alpha is not None:
            rgba = np.dstack([rgb, alpha])
            return Image.fromarray(rgba, mode="RGBA")
        return Image.fromarray(rgb, mode="RGB")

    if fmt == "jpeg":
        if alpha is not None:
            a = (alpha.astype(np.float32) / 255.0)[:, :, None]
            flattened = np.clip(
                rgb.astype(np.float32) * a + 255.0 * (1.0 - a),
                0.0,
                255.0,
            ).astype(np.uint8)
            return Image.fromarray(flattened, mode="RGB")
        return Image.fromarray(rgb, mode="RGB")

    raise ValueError(f"Unsupported export format: {export_format}")


def compute_resize_dimensions(
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    lock_aspect: bool,
    no_upscale: bool,
) -> tuple[int, int]:
    """Compute destination (width, height) honoring aspect lock and no-upscale constraints."""
    if lock_aspect:
        scale = min(target_w / src_w, target_h / src_h)
        if no_upscale:
            scale = min(1.0, scale)
        dst_w = max(1, int(round(src_w * scale)))
        dst_h = max(1, int(round(src_h * scale)))
        return dst_w, dst_h

    dst_w = min(src_w, target_w) if no_upscale else target_w
    dst_h = min(src_h, target_h) if no_upscale else target_h
    return max(1, int(dst_w)), max(1, int(dst_h))


def apply_pipeline_to_arrays(
    bgr: np.ndarray,
    alpha: np.ndarray | None,
    steps: list[dict[str, Any]],
) -> tuple[np.ndarray, np.ndarray | None]:
    """Execute enabled ordered filter steps on BGR image and optional alpha mask."""
    current_bgr = bgr.copy()
    current_alpha = alpha.copy() if alpha is not None else None

    for step in steps:
        if not step.get("enabled", True):
            continue
        step_type = step["type"]
        params = step.get("params", {})

        if step_type == "grayscale":
            gray = cv2.cvtColor(current_bgr, cv2.COLOR_BGR2GRAY)
            current_bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        elif step_type == "gaussian_blur":
            k = int(params.get("kernel_size", 5))
            sigma = float(params.get("sigma", 0.0))
            if k < 1 or k % 2 == 0:
                raise ValueError(f"Invalid Gaussian blur kernel_size={k}; must be odd positive.")
            if k > 1:
                current_bgr = cv2.GaussianBlur(current_bgr, (k, k), sigmaX=sigma, sigmaY=sigma)

        elif step_type == "sharpen":
            amount = float(params.get("amount", 1.0))
            if amount > 0.0:
                blurred = cv2.GaussianBlur(current_bgr, (0, 0), sigmaX=1.5)
                sharpened = (
                    current_bgr.astype(np.float32) * (1.0 + amount)
                    - blurred.astype(np.float32) * amount
                )
                current_bgr = np.clip(sharpened, 0.0, 255.0).astype(np.uint8)

        elif step_type == "canny":
            low = int(params.get("low_threshold", 50))
            high = int(params.get("high_threshold", 150))
            if low >= high:
                raise ValueError(
                    f"Invalid Canny thresholds: low ({low}) must be less than high ({high})."
                )
            gray = cv2.cvtColor(current_bgr, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(gray, low, high)
            current_bgr = cv2.cvtColor(edges, cv2.COLOR_GRAY2BGR)

        elif step_type == "brightness":
            delta = int(params.get("delta", 0))
            if delta != 0:
                shifted = current_bgr.astype(np.int16) + delta
                current_bgr = np.clip(shifted, 0, 255).astype(np.uint8)

        elif step_type == "contrast":
            factor = float(params.get("factor", 1.0))
            if abs(factor - 1.0) > 1e-6:
                adjusted = 128.0 + factor * (current_bgr.astype(np.float32) - 128.0)
                current_bgr = np.clip(adjusted, 0.0, 255.0).astype(np.uint8)

        elif step_type == "resize":
            src_h, src_w = current_bgr.shape[:2]
            dst_w, dst_h = compute_resize_dimensions(
                src_w=src_w,
                src_h=src_h,
                target_w=int(params.get("width", src_w)),
                target_h=int(params.get("height", src_h)),
                lock_aspect=bool(params.get("lock_aspect", True)),
                no_upscale=bool(params.get("no_upscale", True)),
            )
            if (dst_w, dst_h) != (src_w, src_h):
                interp = (
                    cv2.INTER_AREA
                    if (dst_w * dst_h) < (src_w * src_h)
                    else cv2.INTER_LINEAR
                )
                current_bgr = cv2.resize(current_bgr, (dst_w, dst_h), interpolation=interp)
                if current_alpha is not None:
                    current_alpha = cv2.resize(
                        current_alpha, (dst_w, dst_h), interpolation=interp
                    )
        else:
            raise ValueError(f"Unsupported filter step type: {step_type}")

    return current_bgr, current_alpha


def inspect_image_file(
    path: Path,
    max_file_bytes: int,
    max_pixels: int,
    max_dimension: int,
) -> dict[str, Any]:
    """Validate and inspect an uploaded image file without modifying the original."""
    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        return {"valid": False, "size_bytes": size_bytes, "error": "File is empty."}
    if size_bytes > max_file_bytes:
        return {
            "valid": False,
            "size_bytes": size_bytes,
            "error": f"File exceeds max size limit ({max_file_bytes // (1024 * 1024)} MB).",
        }

    old_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(path) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_PIL_FORMATS:
                return {
                    "valid": False,
                    "size_bytes": size_bytes,
                    "format": fmt or None,
                    "error": f"Unsupported image format '{fmt}'. Allowed: JPEG, PNG, WebP.",
                }
            img.load()
            oriented, was_rotated = apply_exif_orientation(img)
            w, h = oriented.size
            if w <= 0 or h <= 0 or w > max_dimension or h > max_dimension:
                return {
                    "valid": False,
                    "size_bytes": size_bytes,
                    "format": fmt,
                    "width": w,
                    "height": h,
                    "error": f"Image dimensions {w}x{h} exceed max allowed {max_dimension}px.",
                }
            if w * h > max_pixels:
                return {
                    "valid": False,
                    "size_bytes": size_bytes,
                    "format": fmt,
                    "width": w,
                    "height": h,
                    "error": f"Image pixel count ({w * h}) exceeds limit ({max_pixels}).",
                }
            has_alpha = (
                oriented.mode in ("RGBA", "LA")
                or (oriented.mode == "P" and "transparency" in oriented.info)
            )
            return {
                "valid": True,
                "size_bytes": size_bytes,
                "format": fmt,
                "width": w,
                "height": h,
                "has_alpha": has_alpha,
                "exif_rotated": was_rotated,
                "error": None,
            }
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        return {
            "valid": False,
            "size_bytes": size_bytes,
            "error": f"Invalid or corrupt image: {exc}",
        }
    finally:
        Image.MAX_IMAGE_PIXELS = old_max


def process_single_image(task: dict[str, Any]) -> dict[str, Any]:
    """Top-level picklable worker function to decode, filter, encode, and write one image."""
    cv2.setNumThreads(1)
    origin_perf = float(task.get("origin_perf", time.perf_counter()))
    start_perf = time.perf_counter()
    worker_pid = os.getpid()

    item_id = str(task["item_id"])
    order_index = int(task["order_index"])
    original_filename = str(task["original_filename"])
    output_filename = str(task["output_filename"])
    input_path = Path(task["input_path"])
    output_path = Path(task["output_path"])
    steps: list[dict[str, Any]] = task["steps"]
    export_format = str(task["export_format"]).lower()
    jpeg_quality = int(task.get("jpeg_quality", 90))
    max_pixels = int(task.get("max_pixels", 100_000_000))
    max_dimension = int(task.get("max_dimension", 12_000))

    old_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    tmp_path = output_path.with_suffix(output_path.suffix + f".tmp.{worker_pid}")
    try:
        input_bytes = input_path.stat().st_size
        with Image.open(input_path) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_PIL_FORMATS:
                raise ValueError(f"Unsupported format: {fmt}")
            img.load()
            oriented, _ = apply_exif_orientation(img)
            in_w, in_h = oriented.size
            if in_w > max_dimension or in_h > max_dimension:
                raise ValueError(f"Dimensions {in_w}x{in_h} exceed limit {max_dimension}.")
            bgr, alpha = pil_to_bgr_and_alpha(oriented)

        out_bgr, out_alpha = apply_pipeline_to_arrays(bgr, alpha, steps)
        out_h, out_w = out_bgr.shape[:2]
        out_pil = bgr_and_alpha_to_pil(out_bgr, out_alpha, export_format)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        if export_format == "png":
            out_pil.save(tmp_path, format="PNG")
        elif export_format == "jpeg":
            out_pil.save(tmp_path, format="JPEG", quality=jpeg_quality, optimize=True)
        else:
            raise ValueError(f"Unsupported export format: {export_format}")

        tmp_path.replace(output_path)
        output_bytes = output_path.stat().st_size
        end_perf = time.perf_counter()

        return {
            "item_id": item_id,
            "order_index": order_index,
            "original_filename": original_filename,
            "output_filename": output_filename,
            "status": "completed",
            "input_width": in_w,
            "input_height": in_h,
            "output_width": out_w,
            "output_height": out_h,
            "input_bytes": input_bytes,
            "output_bytes": output_bytes,
            "has_alpha": alpha is not None,
            "worker_pid": worker_pid,
            "started_offset_ms": round((start_perf - origin_perf) * 1000.0, 3),
            "ended_offset_ms": round((end_perf - origin_perf) * 1000.0, 3),
            "duration_ms": round((end_perf - start_perf) * 1000.0, 3),
            "error": None,
        }
    except Exception as exc:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        end_perf = time.perf_counter()
        return {
            "item_id": item_id,
            "order_index": order_index,
            "original_filename": original_filename,
            "output_filename": output_filename,
            "status": "failed",
            "worker_pid": worker_pid,
            "started_offset_ms": round((start_perf - origin_perf) * 1000.0, 3),
            "ended_offset_ms": round((end_perf - origin_perf) * 1000.0, 3),
            "duration_ms": round((end_perf - start_perf) * 1000.0, 3),
            "error": str(exc),
        }
    finally:
        Image.MAX_IMAGE_PIXELS = old_max
