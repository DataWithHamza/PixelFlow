"""Empirical research experiment runner using PixelFlow's actual benchmark engine."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services.benchmark_service import run_benchmark_suite


def make_synthetic_image(path: Path, width: int, height: int, seed: int) -> dict:
    x = np.linspace(0, 255, width, dtype=np.uint8)[None, :]
    y = np.linspace(0, 255, height, dtype=np.uint8)[:, None]
    r = np.broadcast_to(x, (height, width))
    g = np.broadcast_to(y, (height, width))
    b = (((r.astype(np.uint16) + g.astype(np.uint16)) // 2 + seed * 17) % 256).astype(np.uint8)
    base = np.dstack([r, g, b])
    img = Image.fromarray(base, mode="RGB")
    draw = ImageDraw.Draw(img)
    for k in range(8):
        x0 = (width * (k + 1)) // 12
        y0 = (height * ((k + seed) % 6 + 1)) // 10
        draw.rectangle([x0, y0, x0 + width // 8, y0 + height // 8], outline=(13, 148, 136), width=3)
    draw.ellipse([width // 3, height // 3, int(width * 0.8), int(height * 0.8)], outline=(240, 80, 60), width=4)
    img.save(path, format="PNG")
    return {
        "item_id": f"exp_{seed}",
        "order_index": seed,
        "original_filename": path.name,
        "output_filename": path.name,
        "input_path": str(path),
        "input_width": width,
        "input_height": height,
        "input_bytes": path.stat().st_size,
    }


def main() -> None:
    cheap_pipeline = {
        "steps": [
            {"id": "g1", "type": "grayscale", "enabled": True, "params": {}},
        ],
        "export": {"format": "png", "jpeg_quality": 90},
    }
    heavy_pipeline = {
        "steps": [
            {"id": "b1", "type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 15, "sigma": 2.5}},
            {"id": "s1", "type": "sharpen", "enabled": True, "params": {"amount": 1.4}},
            {"id": "c1", "type": "contrast", "enabled": True, "params": {"factor": 1.25}},
            {"id": "e1", "type": "canny", "enabled": True, "params": {"low_threshold": 50, "high_threshold": 150}},
        ],
        "export": {"format": "png", "jpeg_quality": 90},
    }

    configs = [
        ("low_res_640x480_cheap", 640, 480, cheap_pipeline, [2, 4, 8, 16]),
        ("low_res_640x480_heavy", 640, 480, heavy_pipeline, [2, 4, 8, 16]),
        ("high_res_1920x1080_cheap", 1920, 1080, cheap_pipeline, [2, 4, 8, 16]),
        ("high_res_1920x1080_heavy", 1920, 1080, heavy_pipeline, [2, 4, 8, 16]),
    ]

    all_results = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for label, w, h, pipeline, batch_sizes in configs:
            src_dir = tmp_path / f"src_{label}"
            src_dir.mkdir(parents=True, exist_ok=True)
            max_n = max(batch_sizes)
            pool_items = [
                make_synthetic_image(src_dir / f"img_{i:02d}.png", w, h, i)
                for i in range(max_n)
            ]
            for n in batch_sizes:
                bench_dir = tmp_path / f"bench_{label}_n{n}"
                report = run_benchmark_suite(
                    items=pool_items[:n],
                    pipeline=pipeline,
                    benchmark_cfg={"worker_counts": [1, 2, 4, 8], "trials": 3, "warmup": True},
                    bench_root_dir=bench_dir,
                    cancel_event=threading.Event(),
                )
                shutil.rmtree(bench_dir, ignore_errors=True)
                all_results.append(
                    {
                        "experiment": label,
                        "resolution": f"{w}x{h}",
                        "batch_size": n,
                        "serial_median_s": report["serial_median_seconds"],
                        "summaries": [
                            {
                                "mode": s["mode"],
                                "req_w": s["requested_workers"],
                                "act_w": s["actual_workers"],
                                "startup_s": s["pool_startup_seconds"],
                                "median_s": s["median_seconds"],
                                "speedup": s["speedup"],
                                "efficiency_pct": s["efficiency_pct"],
                                "time_saved_pct": s["time_saved_pct"],
                                "throughput": s["throughput_img_per_s"],
                                "peak_rss_mb": s["peak_rss_mb"],
                            }
                            for s in report["summaries"]
                        ],
                    }
                )
                print(
                    f"[{label} N={n}] serial={report['serial_median_seconds']:.4f}s | "
                    + ", ".join(
                        f"p{s['actual_workers']}={s['median_seconds']:.4f}s ({s['speedup']}x)"
                        for s in report["summaries"]
                        if s["mode"] == "parallel"
                    )
                )

    out_json = ROOT / "docs" / "measured_experiments.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(all_results, indent=2))
    print(f"Saved measured results to {out_json}")


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
