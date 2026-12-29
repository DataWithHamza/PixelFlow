from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw


def generate_all_fixtures(out_dir: Path) -> dict[str, Path]:
    """Generate deterministic reproducible test images for unit, API, and UI verification."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # 1. Smooth RGB gradient (640x480)
    w, h = 640, 480
    x = np.linspace(0, 255, w, dtype=np.uint8)[None, :]
    y = np.linspace(0, 255, h, dtype=np.uint8)[:, None]
    r = np.broadcast_to(x, (h, w))
    g = np.broadcast_to(y, (h, w))
    b = ((r.astype(np.uint16) + g.astype(np.uint16)) // 2).astype(np.uint8)
    grad = np.dstack([r, g, b])
    grad_path = out_dir / "gradient.png"
    Image.fromarray(grad, mode="RGB").save(grad_path, format="PNG")
    paths["gradient"] = grad_path

    # 2. Colored corners (400x400): TL=Red, TR=Green, BL=Blue, BR=Yellow
    corners = np.zeros((400, 400, 3), dtype=np.uint8)
    corners[:200, :200] = [255, 0, 0]
    corners[:200, 200:] = [0, 255, 0]
    corners[200:, :200] = [0, 0, 255]
    corners[200:, 200:] = [255, 255, 0]
    corners_path = out_dir / "colored_corners.png"
    Image.fromarray(corners, mode="RGB").save(corners_path, format="PNG")
    paths["colored_corners"] = corners_path

    # 3. Transparent RGBA PNG (320x240) with fully transparent left and semi-transparent right
    rgba = np.zeros((240, 320, 4), dtype=np.uint8)
    rgba[:, :160] = [20, 140, 130, 0]      # fully transparent teal
    rgba[:, 160:] = [20, 140, 130, 128]    # 50% alpha teal
    rgba[60:180, 100:220] = [220, 50, 50, 255]  # opaque red square
    trans_path = out_dir / "transparent.png"
    Image.fromarray(rgba, mode="RGBA").save(trans_path, format="PNG")
    paths["transparent"] = trans_path

    # 4. Sharp edges checkerboard + shapes (800x600)
    edges_img = Image.new("RGB", (800, 600), (245, 245, 245))
    draw = ImageDraw.Draw(edges_img)
    for row in range(0, 600, 60):
        for col in range(0, 800, 80):
            if ((row // 60) + (col // 80)) % 2 == 0:
                draw.rectangle([col, row, col + 60, row + 45], fill=(20, 25, 35))
    draw.ellipse([280, 180, 520, 420], outline=(13, 148, 136), width=8)
    sharp_path = out_dir / "sharp_edges.png"
    edges_img.save(sharp_path, format="PNG")
    paths["sharp_edges"] = sharp_path

    # 5. EXIF-rotated JPEG (stored 300x200 with EXIF Orientation=6 -> should display as 200x300)
    exif_base = Image.new("RGB", (300, 200), (240, 240, 240))
    edraw = ImageDraw.Draw(exif_base)
    edraw.rectangle([0, 0, 150, 200], fill=(0, 128, 128))
    exif = Image.Exif()
    exif[274] = 6  # Rotate 90 CW
    exif_path = out_dir / "exif_rotated.jpg"
    exif_base.save(exif_path, format="JPEG", quality=92, exif=exif.tobytes())
    paths["exif_rotated"] = exif_path

    # 6. WebP sample (500x350)
    webp_path = out_dir / "sample.webp"
    edges_img.resize((500, 350)).save(webp_path, format="WEBP", quality=90)
    paths["webp"] = webp_path

    # 7. Corrupt file
    corrupt_path = out_dir / "corrupt.jpg"
    corrupt_path.write_bytes(b"NOT_A_VALID_JPEG_HEADER_1234567890")
    paths["corrupt"] = corrupt_path

    return paths


if __name__ == "__main__":
    target = Path(__file__).resolve().parent
    generated = generate_all_fixtures(target)
    for k, v in generated.items():
        print(f"{k}: {v}")
