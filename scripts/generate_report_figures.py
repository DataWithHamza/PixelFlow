from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.workers.image_worker import (
    apply_pipeline_to_arrays,
    bgr_and_alpha_to_pil,
    pil_to_bgr_and_alpha,
)

ASSETS = ROOT / "docs" / "report_assets"
FIXTURES = ROOT / "tests" / "fixtures"
EXP_JSON = ROOT / "docs" / "measured_experiments.json"

TEAL = "#0d9488"
TEAL_DARK = "#0f766e"
CHARCOAL = "#1e293b"
SLATE = "#475569"
AMBER = "#d97706"
ROSE = "#dc2626"
SKY = "#0284c7"


def build_architecture_diagram() -> None:
    fig, ax = plt.subplots(figsize=(10.5, 5.4), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 56)
    ax.axis("off")
    fig.patch.set_facecolor("#ffffff")

    def box(x: float, y: float, w: float, h: float, title: str, sub: str, fc: str = "#f8fafc", ec: str = TEAL) -> None:
        rect = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.6,rounding_size=1.2",
            facecolor=fc, edgecolor=ec, linewidth=1.6,
        )
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center", fontsize=9.5, fontweight="bold", color=CHARCOAL)
        ax.text(x + w / 2, y + h * 0.30, sub, ha="center", va="center", fontsize=7.6, color=SLATE)

    def arrow(x1: float, y1: float, x2: float, y2: float, label: str = "", color: str = SLATE) -> None:
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>,head_width=0.45,head_length=0.7", color=color, lw=1.4),
        )
        if label:
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2 + 1.3
            ax.text(mx, my, label, ha="center", va="center", fontsize=7.0, color=CHARCOAL,
                    bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="none", alpha=0.85))

    ax.text(50, 53.5, "PixelFlow System Overview (How the Parts Connect)", ha="center", va="center",
            fontsize=12, fontweight="bold", color=CHARCOAL)

    # Layer 1: UI
    box(3, 30, 22, 16, "React Web App", "127.0.0.1:5173\nBatch Editor | Benchmarks | History\nBefore/After Slider & Charts", fc="#f0fdfa", ec=TEAL)

    # Layer 2: FastAPI
    box(34, 30, 25, 16, "FastAPI Server (1 Worker)", "127.0.0.1:8000 (no reload)\nUpload, Preview & ZIP Export\nWebSocket + Polling Updates", fc="#ffffff", ec=CHARCOAL)

    # SQLite DB
    box(34, 8, 25, 13, "SQLite Database", "data/pixelflow.db (WAL)\nSaves Batches, Jobs & Benchmarks\nAuto-cleanup after 24 hours", fc="#f8fafc", ec=SLATE)

    # Coordinator Thread
    box(68, 35, 29, 13, "Background Job Runner", "Runs outside web loop\nGives next image when worker is free\nCaps workers by CPU, batch & RAM", fc="#f0fdfa", ec=TEAL_DARK)

    # Serial vs Parallel Workers
    box(68, 19, 13.5, 10, "Serial Mode", "One-by-one loop\n1 OpenCV thread", fc="#fffbeb", ec=AMBER)
    box(83.5, 19, 14.5, 10, "Parallel Mode", "ProcessPoolExecutor\n1–8 worker processes", fc="#f0f9ff", ec=SKY)

    # Disk Storage
    box(68, 4, 29, 9, "Local Folders (data/)", "Keeps original uploads safe\nWrites outputs & ZIP + manifest.json", fc="#f8fafc", ec=SLATE)

    arrow(25.6, 40, 33.4, 40, "HTTP", TEAL_DARK)
    arrow(25.6, 34, 33.4, 34, "WebSocket", SKY)
    arrow(46.5, 29.4, 46.5, 21.6, "Save State", SLATE)
    arrow(59.6, 41.5, 67.4, 41.5, "Start Job", TEAL_DARK)
    arrow(67.4, 36.5, 59.6, 17.0, "Save Progress", SLATE)
    arrow(74.5, 34.4, 74.5, 29.6, "", AMBER)
    arrow(90.5, 34.4, 90.5, 29.6, "", SKY)
    arrow(74.5, 18.4, 74.5, 13.6, "Read/Write", SLATE)
    arrow(90.5, 18.4, 90.5, 13.6, "Read/Write", SLATE)

    plt.tight_layout()
    plt.savefig(ASSETS / "fig1_architecture.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def build_pipeline_strip() -> None:
    with Image.open(FIXTURES / "sharp_edges.png") as im:
        bgr_sharp, _ = pil_to_bgr_and_alpha(im)

    stages = [
        ("1. Original Input\n(800x600 RGB)", bgr_sharp),
        ("2. Grayscale\n(BGR->Gray->BGR)", apply_pipeline_to_arrays(bgr_sharp, None, [{"type": "grayscale", "enabled": True, "params": {}}])[0]),
        ("3. Gaussian Blur\n(k=9, sigma=2.0)", apply_pipeline_to_arrays(bgr_sharp, None, [{"type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 9, "sigma": 2.0}}])[0]),
        ("4. Sharpen + Contrast\n(amt=1.5, 1.3x)", apply_pipeline_to_arrays(bgr_sharp, None, [{"type": "sharpen", "enabled": True, "params": {"amount": 1.5}}, {"type": "contrast", "enabled": True, "params": {"factor": 1.3}}])[0]),
        ("5. Canny Edge Map\n(low=50, high=150)", apply_pipeline_to_arrays(bgr_sharp, None, [{"type": "grayscale", "enabled": True, "params": {}}, {"type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 5, "sigma": 1.2}}, {"type": "canny", "enabled": True, "params": {"low_threshold": 50, "high_threshold": 150}}])[0]),
    ]

    with Image.open(FIXTURES / "transparent.png") as tim:
        tbgr, talpha = pil_to_bgr_and_alpha(tim)
    jpg_flat = bgr_and_alpha_to_pil(tbgr, talpha, "jpeg")

    fig, axes = plt.subplots(1, 6, figsize=(12.2, 2.7), dpi=300)
    fig.patch.set_facecolor("#ffffff")
    for idx, (label, arr) in enumerate(stages):
        rgb = np.asarray(bgr_and_alpha_to_pil(arr, None, "png"))
        axes[idx].imshow(rgb)
        axes[idx].set_title(label, fontsize=8.2, fontweight="bold", color=CHARCOAL, pad=5)
        axes[idx].set_xticks([])
        axes[idx].set_yticks([])
        for sp in axes[idx].spines.values():
            sp.set_edgecolor("#cbd5e1")

    axes[5].imshow(np.asarray(jpg_flat))
    axes[5].set_title("6. Alpha -> JPEG\n(Flattened #FFFFFF)", fontsize=8.2, fontweight="bold", color=TEAL_DARK, pad=5)
    axes[5].set_xticks([])
    axes[5].set_yticks([])
    for sp in axes[5].spines.values():
        sp.set_edgecolor(TEAL)
        sp.set_linewidth(1.5)

    plt.tight_layout()
    plt.savefig(ASSETS / "fig2_pipeline_stages.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def build_scaling_charts() -> None:
    data = json.loads(EXP_JSON.read_text())
    groups = [
        ("low_res_640x480_cheap", "Low Res (640x480) — Cheap (Grayscale)"),
        ("low_res_640x480_heavy", "Low Res (640x480) — Heavy (Blur+Sharp+Contrast+Canny)"),
        ("high_res_1920x1080_cheap", "High Res (1920x1080) — Cheap (Grayscale)"),
        ("high_res_1920x1080_heavy", "High Res (1920x1080) — Heavy (Blur+Sharp+Contrast+Canny)"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(10.5, 6.8), dpi=300)
    fig.patch.set_facecolor("#ffffff")
    colors = {2: SKY, 4: TEAL, 8: AMBER, 16: CHARCOAL}

    for ax, (exp_key, title) in zip(axes.flat, groups):
        subset = [d for d in data if d["experiment"] == exp_key]
        for row in subset:
            n = row["batch_size"]
            xs = [1] + [s["act_w"] for s in row["summaries"] if s["mode"] == "parallel"]
            ys = [1.0] + [s["speedup"] for s in row["summaries"] if s["mode"] == "parallel"]
            # Deduplicate x in case of capping at N=2 or N=4
            pts = {}
            for x, y in zip(xs, ys):
                pts[x] = y
            sx = sorted(pts.keys())
            sy = [pts[k] for k in sx]
            ax.plot(sx, sy, marker="o", linewidth=2.0, markersize=5, color=colors[n], label=f"Batch N={n} (Ts={row['serial_median_s']:.3f}s)")

        ax.axhline(1.0, color=ROSE, linestyle="--", linewidth=1.1, label="Serial Baseline (1.0x)")
        ax.set_title(title, fontsize=9.2, fontweight="bold", color=CHARCOAL)
        ax.set_xlabel("Actual Worker Processes (p)", fontsize=8.2, color=SLATE)
        ax.set_ylabel("Speedup (Ts / Tp)", fontsize=8.2, color=SLATE)
        ax.set_xticks([1, 2, 4, 7, 8])
        ax.set_ylim(0.5, 3.3)
        ax.grid(True, linestyle=":", alpha=0.6)
        ax.legend(fontsize=7.0, loc="upper left", frameon=True)

    fig.suptitle("Observed Parallel Speedup vs Worker Count Across Resolution, Filter Cost & Batch Size",
                 fontsize=11.5, fontweight="bold", color=CHARCOAL, y=0.99)
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    plt.savefig(ASSETS / "fig5_scaling_grid.png", dpi=300, bbox_inches="tight")
    plt.close(fig)

    # Figure 6: Cold-Start (spawn + batch) vs Serial across batch sizes
    fig2, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 3.9), dpi=300)
    fig2.patch.set_facecolor("#ffffff")

    for ax, exp_key, title in [
        (ax1, "low_res_640x480_cheap", "640x480 Cheap: Spawn Overhead Dominates"),
        (ax2, "high_res_1920x1080_heavy", "1920x1080 Heavy: Cold-Start Crossover at N=8–16"),
    ]:
        subset = sorted([d for d in data if d["experiment"] == exp_key], key=lambda x: x["batch_size"])
        ns = [r["batch_size"] for r in subset]
        serial_t = [r["serial_median_s"] for r in subset]
        best_warm = []
        best_cold = []
        for r in subset:
            pars = [s for s in r["summaries"] if s["mode"] == "parallel"]
            best = min(pars, key=lambda s: s["median_s"])
            best_warm.append(best["median_s"])
            best_cold.append(best["median_s"] + best["startup_s"])

        x = np.arange(len(ns))
        w = 0.26
        ax.bar(x - w, serial_t, width=w, color=SLATE, label="Serial Loop (Ts)")
        ax.bar(x, best_warm, width=w, color=TEAL, label="Best Parallel Warmed (Tp)")
        ax.bar(x + w, best_cold, width=w, color=AMBER, label="Parallel Cold-Start (Tp + Spawn)")
        ax.set_xticks(x)
        ax.set_xticklabels([f"N={n}" for n in ns], fontsize=8.5)
        ax.set_ylabel("Total Time (seconds)", fontsize=8.5, color=SLATE)
        ax.set_title(title, fontsize=9.2, fontweight="bold", color=CHARCOAL)
        ax.grid(True, axis="y", linestyle=":", alpha=0.6)
        ax.legend(fontsize=7.3, loc="upper left")

    fig2.suptitle("Cold-Start Process Spawn Cost vs Warmed Pool Execution",
                  fontsize=11, fontweight="bold", color=CHARCOAL, y=0.99)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(ASSETS / "fig6_cold_vs_warm.png", dpi=300, bbox_inches="tight")
    plt.close(fig2)


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    build_architecture_diagram()
    build_pipeline_strip()
    build_scaling_charts()
    print(f"Generated figures in {ASSETS}")


if __name__ == "__main__":
    main()
