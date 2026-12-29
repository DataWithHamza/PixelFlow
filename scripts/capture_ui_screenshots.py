from __future__ import annotations

import re
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
OUT_DIR = ROOT / "docs" / "report_assets"
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
FRONTEND_URL = "http://127.0.0.1:5173"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME_PATH, headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.goto(FRONTEND_URL, wait_until="networkidle")
        page.get_by_text("CPUs").first.wait_for(timeout=10_000)

        upload_paths = [
            str(FIXTURES / "gradient.png"),
            str(FIXTURES / "colored_corners.png"),
            str(FIXTURES / "transparent.png"),
            str(FIXTURES / "sharp_edges.png"),
            str(FIXTURES / "exif_rotated.jpg"),
            str(FIXTURES / "sample.webp"),
            str(FIXTURES / "corrupt.jpg"),
        ]
        page.locator('input[type="file"]').set_input_files(upload_paths)
        page.get_by_text("7 files").wait_for(timeout=10_000)
        page.get_by_text("sharp_edges.png").first.click()
        page.get_by_alt_text("After processing").wait_for(timeout=10_000)
        page.get_by_role("button", name="Edge Map").click()
        time.sleep(0.7)

        # Run a parallel job so the Batch Editor screenshot shows live counts, PIDs, and ZIP download
        page.get_by_role("button", name=re.compile(r"^Run Parallel")).click()
        page.get_by_role("link", name="Download ZIP").wait_for(timeout=30_000)
        time.sleep(0.4)
        page.screenshot(path=str(OUT_DIR / "ui_batch_editor.png"), full_page=False)

        # Benchmarks tab: run 1, 2, 4 pools for clean charts + Gantt timeline
        page.get_by_role("button", name="Benchmarks").click()
        page.get_by_role("button", name="8", exact=True).click()
        page.get_by_role("button", name="Run Benchmark Suite").click()
        page.get_by_text("Measured Benchmark Report").wait_for(timeout=60_000)
        page.get_by_text("Worker Process Overlap Timeline").wait_for(timeout=10_000)
        time.sleep(0.6)
        page.screenshot(path=str(OUT_DIR / "ui_benchmarks.png"), full_page=True)

        # History tab
        page.get_by_role("button", name="History").click()
        page.get_by_text("Job History").wait_for(timeout=5_000)
        time.sleep(0.4)
        page.screenshot(path=str(OUT_DIR / "ui_history.png"), full_page=False)

        browser.close()
    print(f"Captured UI screenshots in {OUT_DIR}")


if __name__ == "__main__":
    main()
