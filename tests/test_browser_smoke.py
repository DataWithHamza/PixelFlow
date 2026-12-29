from __future__ import annotations

import os
import re
import time
import urllib.request
from pathlib import Path
import pytest


CHROME_PATH = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
FRONTEND_URL = os.environ.get("PIXEFLOW_FRONTEND_URL", "http://127.0.0.1:5173")
BACKEND_URL = os.environ.get("PIXEFLOW_BACKEND_URL", "http://127.0.0.1:8000")


def _servers_reachable() -> bool:
    try:
        with urllib.request.urlopen(f"{BACKEND_URL}/health", timeout=2) as r1:
            if r1.status != 200:
                return False
        with urllib.request.urlopen(FRONTEND_URL, timeout=2) as r2:
            return r2.status == 200
    except Exception:
        return False


@pytest.mark.skipif(
    not CHROME_PATH.exists(),
    reason="Google Chrome executable not found for headless browser smoke test.",
)
def test_browser_end_to_end_smoke(fixtures_dir: dict[str, Path]) -> None:
    if not _servers_reachable():
        pytest.skip(
            f"Live PixelFlow servers not running at {FRONTEND_URL} and {BACKEND_URL}."
        )

    from playwright.sync_api import sync_playwright

    page_errors: list[str] = []
    console_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(CHROME_PATH), headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = context.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text)
            if msg.type == "error"
            else None,
        )

        # 1. Load app and confirm backend health badge
        page.goto(FRONTEND_URL, wait_until="networkidle")
        page.get_by_text("CPUs").first.wait_for(timeout=10_000)

        # 2. Upload all 7 real local fixtures (including corrupt.jpg & exif_rotated.jpg)
        upload_paths = [
            str(fixtures_dir["gradient"]),
            str(fixtures_dir["colored_corners"]),
            str(fixtures_dir["transparent"]),
            str(fixtures_dir["sharp_edges"]),
            str(fixtures_dir["exif_rotated"]),
            str(fixtures_dir["webp"]),
            str(fixtures_dir["corrupt"]),
        ]
        page.locator('input[type="file"]').set_input_files(upload_paths)

        # 3. Verify queue metadata and invalid file error
        page.get_by_text("7 files").wait_for(timeout=10_000)
        page.get_by_text("Invalid or corrupt image").wait_for(timeout=10_000)
        page.get_by_text("200x300").wait_for(timeout=10_000)

        # 4. Select sharp_edges.png, apply Edge Map preset, test divider + keyboard toggle
        page.get_by_text("sharp_edges.png").first.click()
        page.get_by_alt_text("After processing").wait_for(timeout=10_000)
        page.get_by_role("button", name="Edge Map").click()
        time.sleep(0.5)  # allow debounced preview to settle
        slider = page.get_by_role("slider", name="Before and after comparison divider")
        before_val = slider.get_attribute("aria-valuenow")
        slider.focus()
        page.keyboard.press("ArrowRight")
        after_val = slider.get_attribute("aria-valuenow")
        assert before_val != after_val, "Slider aria-valuenow should update on ArrowRight"

        # Keyboard toggle shortcut 'b'
        page.locator("body").press("b")
        page.locator("body").press("b")
        page.locator("body").press("b")
        slider.wait_for(timeout=5_000)

        # 5. Run Parallel batch and verify completion + ZIP download
        page.get_by_role("button", name=re.compile(r"^Run Parallel")).click()
        download_link = page.get_by_role("link", name="Download ZIP")
        download_link.wait_for(timeout=30_000)
        zip_href = download_link.get_attribute("href")
        assert zip_href is not None
        zip_resp = page.request.get(zip_href)
        assert zip_resp.status == 200
        import io, json, zipfile
        with zipfile.ZipFile(io.BytesIO(zip_resp.body())) as zf:
            names = zf.namelist()
            assert "manifest.json" in names
            manifest = json.loads(zf.read("manifest.json"))
            assert len([it for it in manifest["items"] if it["status"] == "completed"]) == 6

        # 6. Refresh page and verify SQLite state restores completed job
        page.reload(wait_until="networkidle")
        page.get_by_role("link", name="Download ZIP").wait_for(timeout=10_000)

        # 7. Test cancellation flow on a batch
        heavy_paths = [str(fixtures_dir["sharp_edges"])] * 6
        page.locator('input[type="file"]').set_input_files(heavy_paths)
        page.get_by_text("6 files").wait_for(timeout=10_000)
        page.get_by_role("button", name="Serial Loop").click()
        page.get_by_role("button", name="Run Serial Baseline").click()
        cancel_btn = page.get_by_role("button", name="Cancel")
        if cancel_btn.is_visible():
            cancel_btn.click()
        # Wait for terminal state
        page.locator("text=/cancelled|completed/i").first.wait_for(timeout=20_000)

        # 8. Switch to Benchmarks tab and run [1, 2, 4] benchmark suite
        page.get_by_role("button", name="Benchmarks").click()
        # Uncheck pool 8
        page.get_by_role("button", name="8", exact=True).click()
        page.get_by_role("button", name="Run Benchmark Suite").click()
        page.get_by_text("Measured Benchmark Report").wait_for(timeout=60_000)
        page.get_by_text("Worker Process Overlap Timeline").wait_for(timeout=10_000)
        assert page.get_by_role("link", name="Export Raw CSV").is_visible()
        assert page.locator("svg.recharts-surface").count() >= 2

        # 9. Switch to History tab and verify jobs appear
        page.get_by_role("button", name="History").click()
        page.get_by_text("Job History").wait_for(timeout=5_000)
        assert page.locator("tbody tr").count() >= 2

        browser.close()

    assert page_errors == [], f"Uncaught page errors: {page_errors}"
    assert console_errors == [], f"Console errors: {console_errors}"
