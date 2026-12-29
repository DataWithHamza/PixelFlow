from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

from PIL import Image

from app.config import settings
from app.workers.image_worker import (
    apply_exif_orientation,
    apply_pipeline_to_arrays,
    bgr_and_alpha_to_pil,
    pil_to_bgr_and_alpha,
)


def _encode_data_url(pil_img: Image.Image, fmt: str = "png", quality: int = 90) -> str:
    buf = io.BytesIO()
    fmt_lower = fmt.lower()
    if fmt_lower == "jpeg":
        pil_img.save(buf, format="JPEG", quality=quality, optimize=True)
        mime = "image/jpeg"
    else:
        pil_img.save(buf, format="PNG")
        mime = "image/png"
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def render_thumbnail_png(input_path: Path, thumb_path: Path, max_side: int = 240) -> None:
    """Create a lightweight PNG thumbnail with EXIF orientation applied."""
    with Image.open(input_path) as img:
        oriented, _ = apply_exif_orientation(img)
        copy_img = oriented.copy()
    copy_img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    copy_img.save(thumb_path, format="PNG")


def generate_live_preview(
    input_path: Path,
    steps: list[dict[str, Any]],
    export_format: str = "png",
    jpeg_quality: int = 90,
    max_side: int | None = None,
) -> dict[str, Any]:
    """Run the exact backend pipeline on a downscaled copy for responsive UI preview."""
    limit = max_side or settings.preview_max_side
    with Image.open(input_path) as img:
        img.load()
        oriented, _ = apply_exif_orientation(img)
        orig_w, orig_h = oriented.size

        working = oriented.copy()
        if max(orig_w, orig_h) > limit:
            working.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        preview_in_w, preview_in_h = working.size

        bgr, alpha = pil_to_bgr_and_alpha(working)

    # Render original preview (with JPEG alpha flattening note reflected if jpeg chosen? Keep before as true original)
    before_pil = bgr_and_alpha_to_pil(bgr, alpha, "png")
    out_bgr, out_alpha = apply_pipeline_to_arrays(bgr, alpha, steps)
    out_h, out_w = out_bgr.shape[:2]
    after_pil = bgr_and_alpha_to_pil(out_bgr, out_alpha, export_format)

    scaled = (preview_in_w, preview_in_h) != (orig_w, orig_h)
    return {
        "original_width": orig_w,
        "original_height": orig_h,
        "preview_input_width": preview_in_w,
        "preview_input_height": preview_in_h,
        "preview_output_width": out_w,
        "preview_output_height": out_h,
        "downscaled": scaled,
        "has_alpha": alpha is not None,
        "before_data_url": _encode_data_url(before_pil, "png"),
        "after_data_url": _encode_data_url(after_pil, export_format, jpeg_quality),
        "scale_note": (
            f"Preview processed at {preview_in_w}x{preview_in_h} (full image is {orig_w}x{orig_h}). "
            "Fixed-pixel blur kernels and Canny edge thresholds operate on preview pixels and may appear slightly different at full resolution."
            if scaled
            else f"Preview processed at native resolution ({orig_w}x{orig_h})."
        ),
    }
