from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from app.models import FilterStep
from app.services.zip_service import assign_distinct_output_filenames
from app.workers.image_worker import (
    apply_exif_orientation,
    apply_pipeline_to_arrays,
    bgr_and_alpha_to_pil,
    inspect_image_file,
    pil_to_bgr_and_alpha,
    process_single_image,
)


def test_exif_orientation_applied_once(fixtures_dir: dict[str, Path]) -> None:
    exif_path = fixtures_dir["exif_rotated"]
    meta = inspect_image_file(exif_path, 25_000_000, 100_000_000, 12_000)
    assert meta["valid"] is True
    assert meta["exif_rotated"] is True
    # Stored 300x200 with orientation=6 transposes to 200x300
    assert (meta["width"], meta["height"]) == (200, 300)

    with Image.open(exif_path) as raw:
        assert raw.size == (300, 200)
        oriented, rotated = apply_exif_orientation(raw)
        assert rotated is True
        assert oriented.size == (200, 300)


def test_rgb_bgr_explicit_channel_preservation(fixtures_dir: dict[str, Path], tmp_path: Path) -> None:
    out_path = tmp_path / "corners_out.png"
    res = process_single_image(
        {
            "item_id": "c1",
            "order_index": 0,
            "original_filename": "colored_corners.png",
            "output_filename": "corners_out.png",
            "input_path": str(fixtures_dir["colored_corners"]),
            "output_path": str(out_path),
            "steps": [],
            "export_format": "png",
            "jpeg_quality": 90,
        }
    )
    assert res["status"] == "completed"
    arr = np.asarray(Image.open(out_path))
    assert tuple(arr[50, 50]) == (255, 0, 0)     # TL Red
    assert tuple(arr[50, 350]) == (0, 255, 0)    # TR Green
    assert tuple(arr[350, 50]) == (0, 0, 255)    # BL Blue
    assert tuple(arr[350, 350]) == (255, 255, 0) # BR Yellow


def test_alpha_preservation_png_vs_jpeg_flatten(fixtures_dir: dict[str, Path], tmp_path: Path) -> None:
    trans_path = fixtures_dir["transparent"]
    png_out = tmp_path / "trans_out.png"
    jpg_out = tmp_path / "trans_out.jpg"

    res_png = process_single_image(
        {
            "item_id": "t1",
            "order_index": 0,
            "original_filename": "transparent.png",
            "output_filename": "trans_out.png",
            "input_path": str(trans_path),
            "output_path": str(png_out),
            "steps": [{"id": "s1", "type": "resize", "enabled": True, "params": {"width": 160, "height": 120, "lock_aspect": True, "no_upscale": True}}],
            "export_format": "png",
            "jpeg_quality": 90,
        }
    )
    assert res_png["status"] == "completed"
    with Image.open(png_out) as p_img:
        assert p_img.mode == "RGBA"
        assert p_img.size == (160, 120)
        p_arr = np.asarray(p_img)
        assert p_arr[10, 10, 3] == 0  # Transparent region stays alpha=0

    res_jpg = process_single_image(
        {
            "item_id": "t2",
            "order_index": 0,
            "original_filename": "transparent.png",
            "output_filename": "trans_out.jpg",
            "input_path": str(trans_path),
            "output_path": str(jpg_out),
            "steps": [],
            "export_format": "jpeg",
            "jpeg_quality": 95,
        }
    )
    assert res_jpg["status"] == "completed"
    with Image.open(jpg_out) as j_img:
        assert j_img.mode == "RGB"
        j_arr = np.asarray(j_img)
        # Fully transparent pixel flattened onto white (#FFFFFF)
        assert all(c >= 250 for c in j_arr[10, 10])


def test_filter_order_matters_and_canny_chaining(fixtures_dir: dict[str, Path]) -> None:
    with Image.open(fixtures_dir["sharp_edges"]) as img:
        bgr, alpha = pil_to_bgr_and_alpha(img)

    blur_then_canny = [
        {"id": "1", "type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 7, "sigma": 2.0}},
        {"id": "2", "type": "canny", "enabled": True, "params": {"low_threshold": 50, "high_threshold": 150}},
    ]
    canny_then_blur = [
        {"id": "2", "type": "canny", "enabled": True, "params": {"low_threshold": 50, "high_threshold": 150}},
        {"id": "1", "type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 7, "sigma": 2.0}},
        {"id": "3", "type": "brightness", "enabled": True, "params": {"delta": 20}},
        {"id": "4", "type": "resize", "enabled": True, "params": {"width": 400, "height": 300, "lock_aspect": True, "no_upscale": True}},
    ]

    out1, _ = apply_pipeline_to_arrays(bgr, alpha, blur_then_canny)
    out2, _ = apply_pipeline_to_arrays(bgr, alpha, canny_then_blur)
    assert out1.shape == (600, 800, 3)
    assert out2.shape == (300, 400, 3)
    # Resize out1 to compare shapes and confirm distinct results
    out1_resized, _ = apply_pipeline_to_arrays(out1, None, [canny_then_blur[-1]])
    assert not np.array_equal(out1_resized, out2)


def test_arithmetic_clipping_no_overflow(fixtures_dir: dict[str, Path]) -> None:
    with Image.open(fixtures_dir["gradient"]) as img:
        bgr, alpha = pil_to_bgr_and_alpha(img)
    steps = [
        {"id": "b1", "type": "brightness", "enabled": True, "params": {"delta": 100}},
        {"id": "b2", "type": "brightness", "enabled": True, "params": {"delta": 100}},
        {"id": "c1", "type": "contrast", "enabled": True, "params": {"factor": 3.0}},
    ]
    out, _ = apply_pipeline_to_arrays(bgr, alpha, steps)
    assert out.dtype == np.uint8
    # Rightmost column should saturate cleanly at 255 without wrapping around to low values
    assert out[:, -1, :].min() == 255


def test_invalid_filter_settings_rejected() -> None:
    with pytest.raises(ValidationError):
        FilterStep(id="b1", type="gaussian_blur", params={"kernel_size": 4, "sigma": 0.0})

    with pytest.raises(ValidationError):
        FilterStep(id="b2", type="gaussian_blur", params={"kernel_size": 0, "sigma": 0.0})

    with pytest.raises(ValidationError):
        FilterStep(id="c1", type="canny", params={"low_threshold": 150, "high_threshold": 150})

    with pytest.raises(ValidationError):
        FilterStep(id="c2", type="canny", params={"low_threshold": 200, "high_threshold": 100})

    with pytest.raises(ValidationError):
        FilterStep(id="r1", type="resize", params={"width": 0, "height": 100})


def test_distinct_output_filenames_for_duplicates() -> None:
    names = ["photo.jpg", "photo.png", "Photo.webp", "banner.png"]
    outs = assign_distinct_output_filenames(names, "png")
    assert outs == ["photo.png", "photo_2.png", "Photo_3.png", "banner.png"]
    assert len(set(o.lower() for o in outs)) == len(outs)


def test_corrupt_file_rejected(fixtures_dir: dict[str, Path]) -> None:
    meta = inspect_image_file(fixtures_dir["corrupt"], 25_000_000, 100_000_000, 12_000)
    assert meta["valid"] is False
    assert meta["error"] is not None
