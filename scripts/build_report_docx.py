from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "report_assets"
EXP_JSON = ROOT / "docs" / "measured_experiments.json"
OUT_DOCX = ROOT / "docs" / "PixelFlow_Project_Report.docx"

COLOR_CHARCOAL = RGBColor(0x1E, 0x29, 0x3B)
COLOR_SLATE = RGBColor(0x47, 0x55, 0x69)
COLOR_TEAL_DARK = RGBColor(0x0F, 0x76, 0x6E)
COLOR_WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def set_cell_bg(cell, hex_color: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def set_cell_margins(cell, top: int = 60, bottom: int = 60, left: int = 100, right: int = 100) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def add_field(run, field_text: str) -> None:
    fldChar1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instrText = parse_xml(r'<w:instrText %s xml:space="preserve"> %s </w:instrText>' % (nsdecls("w"), field_text))
    fldChar2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fldChar3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)


def add_heading_1(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pBdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="2" w:color="0D9488"/></w:pBdr>')
    pPr.append(pBdr)
    run = p.add_run(text)
    run.font.name = "Calibri"
    run.font.size = Pt(14)
    run.font.bold = True
    run.font.color.rgb = COLOR_TEAL_DARK


def add_heading_2(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    run.font.name = "Calibri"
    run.font.size = Pt(11)
    run.font.bold = True
    run.font.color.rgb = COLOR_CHARCOAL


def add_body(doc: Document, text: str, space_after: float = 4.0) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(9.8)
    r.font.color.rgb = COLOR_CHARCOAL


def add_bullet(doc: Document, bold_lead: str, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.12
    rb = p.add_run(bold_lead)
    rb.font.name = "Calibri"
    rb.font.size = Pt(9.5)
    rb.font.bold = True
    rb.font.color.rgb = COLOR_CHARCOAL
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(9.5)
    r.font.color.rgb = COLOR_CHARCOAL


def add_callout(doc: Document, title: str, body: str) -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    set_cell_bg(cell, "F0FDFA")
    set_cell_margins(cell, top=85, bottom=85, left=140, right=140)
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        '<w:left w:val="single" w:sz="24" w:space="0" w:color="0D9488"/>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CCFBF1"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CCFBF1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CCFBF1"/>'
        '</w:tcBorders>'
    )
    tcPr.append(tcBorders)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    rt = p.add_run(title + "\n")
    rt.font.name = "Calibri"
    rt.font.size = Pt(9.8)
    rt.font.bold = True
    rt.font.color.rgb = COLOR_TEAL_DARK
    rb = p.add_run(body)
    rb.font.name = "Calibri"
    rb.font.size = Pt(9.5)
    rb.font.color.rgb = COLOR_CHARCOAL


def add_styled_table(
    doc: Document,
    headers: list[str],
    rows: list[list[str]],
    col_widths: list[float] | None = None,
    font_size: float = 8.6,
) -> None:
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False

    tblPr = tbl._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="0F766E"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="0F766E"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    )
    tblPr.append(borders)

    hdr_row = tbl.rows[0]
    for c_idx, h_text in enumerate(headers):
        cell = hdr_row.cells[c_idx]
        if col_widths:
            cell.width = Inches(col_widths[c_idx])
        set_cell_bg(cell, "0F766E")
        set_cell_margins(cell, top=55, bottom=55, left=75, right=75)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h_text)
        r.font.name = "Calibri"
        r.font.size = Pt(font_size)
        r.font.bold = True
        r.font.color.rgb = COLOR_WHITE

    for r_idx, row_vals in enumerate(rows):
        row = tbl.rows[r_idx + 1]
        bg = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row_vals):
            cell = row.cells[c_idx]
            if col_widths:
                cell.width = Inches(col_widths[c_idx])
            set_cell_bg(cell, bg)
            set_cell_margins(cell, top=48, bottom=48, left=75, right=75)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(val)
            r.font.name = "Calibri"
            r.font.size = Pt(font_size)
            r.font.color.rgb = COLOR_CHARCOAL
            if c_idx == 0:
                r.font.bold = True


def add_figure(doc: Document, image_path: Path, width_in: float, caption: str, max_height_in: float | None = None) -> None:
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.paragraph_format.keep_with_next = True
    run = p_img.add_run()
    if max_height_in:
        from PIL import Image
        with Image.open(image_path) as im:
            iw, ih = im.size
        calc_h = width_in * (ih / iw)
        if calc_h > max_height_in:
            width_in = max_height_in * (iw / ih)
    run.add_picture(str(image_path), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(4)
    rc = p_cap.add_run(caption)
    rc.font.name = "Calibri"
    rc.font.size = Pt(8.5)
    rc.font.italic = True
    rc.font.color.rgb = COLOR_SLATE


def build_docx() -> Path:
    doc = Document()

    sec = doc.sections[0]
    sec.page_width = Inches(8.5)
    sec.page_height = Inches(11.0)
    sec.top_margin = Inches(0.60)
    sec.bottom_margin = Inches(0.60)
    sec.left_margin = Inches(0.65)
    sec.right_margin = Inches(0.65)
    sec.different_first_page_header_footer = True

    hdr = sec.header.paragraphs[0]
    hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    rh = hdr.add_run("PixelFlow — Parallel Image Processing System | Project Report")
    rh.font.name = "Calibri"
    rh.font.size = Pt(8.2)
    rh.font.color.rgb = COLOR_SLATE

    ftr = sec.footer.paragraphs[0]
    ftr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    rf1 = ftr.add_run("Parallel & Distributed Computing   |   Page ")
    rf1.font.name = "Calibri"
    rf1.font.size = Pt(8.2)
    rf1.font.color.rgb = COLOR_SLATE
    rf_pg = ftr.add_run()
    rf_pg.font.name = "Calibri"
    rf_pg.font.size = Pt(8.2)
    rf_pg.font.color.rgb = COLOR_SLATE
    add_field(rf_pg, "PAGE")
    rf2 = ftr.add_run(" of ")
    rf2.font.name = "Calibri"
    rf2.font.size = Pt(8.2)
    rf2.font.color.rgb = COLOR_SLATE
    rf_num = ftr.add_run()
    rf_num.font.name = "Calibri"
    rf_num.font.size = Pt(8.2)
    rf_num.font.color.rgb = COLOR_SLATE
    add_field(rf_num, "NUMPAGES")

    # =========================================================================
    # PAGE 1: PROJECT OVERVIEW & TOOLS USED
    # =========================================================================
    banner = doc.add_table(rows=1, cols=1)
    banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    bcell = banner.cell(0, 0)
    bcell.width = Inches(7.2)
    set_cell_bg(bcell, "0F766E")
    set_cell_margins(bcell, top=200, bottom=200, left=200, right=200)
    bp = bcell.paragraphs[0]
    bp.paragraph_format.space_after = Pt(4)
    r_tag = bp.add_run("PARALLEL & DISTRIBUTED COMPUTING — PROJECT REPORT\n")
    r_tag.font.name = "Calibri"
    r_tag.font.size = Pt(9.5)
    r_tag.font.bold = True
    r_tag.font.color.rgb = RGBColor(0x99, 0xF6, 0xE4)

    r_title = bp.add_run("PixelFlow: Parallel Image Processing System\n")
    r_title.font.name = "Calibri"
    r_title.font.size = Pt(22)
    r_title.font.bold = True
    r_title.font.color.rgb = COLOR_WHITE

    r_sub = bp.add_run("Project Design, Image Pipeline, Live UI, and Real CPU Speedup Tests")
    r_sub.font.name = "Calibri"
    r_sub.font.size = Pt(11)
    r_sub.font.color.rgb = RGBColor(0xF0, 0xFD, 0xFA)

    p_meta = doc.add_paragraph()
    p_meta.paragraph_format.space_before = Pt(6)
    p_meta.paragraph_format.space_after = Pt(6)
    rm = p_meta.add_run(
        "Laptop Tested On: Windows 11 · Intel Core i7-10850H (6 Cores / 12 Logical CPUs) · "
        "15.75 GB RAM · Python 3.14.6 · Node.js v24.19.0"
    )
    rm.font.name = "Calibri"
    rm.font.size = Pt(8.8)
    rm.font.bold = True
    rm.font.color.rgb = COLOR_SLATE

    add_heading_1(doc, "1. What PixelFlow Does")
    add_body(
        doc,
        "PixelFlow is a local web application that runs on your own Windows laptop without needing a GPU, "
        "paid API, or internet cloud account. You can upload JPEG, PNG, and WebP images, see their size and "
        "details, build a list of image filters in any order, preview the before/after change live, and then "
        "process the whole batch either one-by-one (Serial) or across multiple CPU processes at once (Parallel). "
        "It also includes a built-in Benchmarks page to test which mode is faster and why.",
    )
    add_callout(
        doc,
        "Main Question Tested in This Project",
        "At what batch size (how many images) does using more CPU processes make a filter pipeline faster than "
        "running images one-by-one? And how do image size (640x480 vs 1920x1080) and filter work (simple vs heavy) "
        "change the answer?",
    )

    add_heading_2(doc, "Tools and Libraries Actually Used in This Project")
    add_styled_table(
        doc,
        ["Part of App", "Tools Used", "What It Does"],
        [
            ["Frontend (frontend/)", "React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons", "Shows Batch Editor, Benchmarks charts, and History pages."],
            ["Backend API (backend/)", "FastAPI, Uvicorn (1 process), WebSockets", "Handles image uploads, previews, jobs, live progress, and ZIP download."],
            ["Image Processing", "OpenCV Headless, Pillow, NumPy", "Fixes EXIF rotation, handles colors/transparency, and runs all 7 filters."],
            ["Parallel Workers", "Python multiprocessing ('spawn'), ProcessPoolExecutor, psutil", "Runs separate Python worker processes and tracks CPU and RAM use."],
            ["Database & Tests", "SQLite (data/pixelflow.db), Pytest, httpx, Playwright", "Saves job history across refreshes and runs 14 automated tests."],
        ],
        col_widths=[1.35, 2.75, 3.1],
        font_size=8.6,
    )

    add_heading_2(doc, "What Was Checked and Verified")
    add_bullet(doc, "Original Files Stay Safe: ", "Uploaded images are saved untouched; every job writes new outputs into its own folder.")
    add_bullet(doc, "Exact Same Output: ", "Tests confirm that Parallel PNG outputs match Serial PNG outputs pixel-for-pixel.")
    add_bullet(doc, "All 14 Tests Pass: ", "Unit tests, API tests, and a real Chrome browser test all passed after our final code edits.")

    # =========================================================================
    # PAGE 2: HOW THE SYSTEM WORKS
    # =========================================================================
    doc.add_page_break()
    add_heading_1(doc, "2. How the System Works")
    add_body(
        doc,
        "The frontend runs on http://127.0.0.1:5173 and talks to the Python FastAPI backend on http://127.0.0.1:8000. "
        "Because Windows does not support Linux-style fork(), Python starts worker processes using 'spawn', which "
        "launches fresh Python processes and imports the worker file.",
    )
    add_figure(
        doc,
        ASSETS / "fig1_architecture.png",
        width_in=7.0,
        max_height_in=3.55,
        caption="Figure 1: How the React frontend, FastAPI backend, SQLite database, background runner, and worker processes connect.",
    )

    add_heading_2(doc, "Important Rules Built Into the Backend")
    add_bullet(doc, "1. Safe Windows Startup (backend/run.py): ", "Starts Uvicorn with 1 worker and reload=False inside if __name__ == '__main__': multiprocessing.freeze_support(), so Windows does not start duplicate servers.")
    add_bullet(doc, "2. Pool Created Only When Needed: ", "ProcessPoolExecutor is never created at the top of a file during import. It is created only when a parallel job or benchmark runs.")
    add_bullet(doc, "3. One OpenCV Thread Per Worker: ", "Each worker runs cv2.setNumThreads(1) so 8 workers do not fight each other by opening extra OpenCV threads.")
    add_bullet(doc, "4. Small Messages Between Processes: ", "Instead of sending huge image arrays to workers, the backend sends only file paths and small filter settings. Each worker reads and saves its own image.")
    add_bullet(doc, "5. One Writer for SQLite: ", "Only the backend coordinator writes to SQLite (WAL mode). Workers return results when done, and unfinished jobs are marked 'interrupted' if the server restarts.")

    add_heading_2(doc, "Backend API Endpoints (backend/app/routes/api.py)")
    add_styled_table(
        doc,
        ["Route", "Type", "What It Does"],
        [
            ["/health", "GET", "Shows Python/OpenCV versions, CPU count, RAM, and active job count."],
            ["/batches & /preview", "POST", "Checks uploaded images and creates a smaller live before/after preview."],
            ["/jobs & /jobs/{id}", "POST / GET", "Starts a serial, parallel, or benchmark job immediately; returns job status and items."],
            ["/ws/jobs/{id}", "WebSocket", "Streams live progress to the browser (falls back to GET /jobs/{id} if closed)."],
            ["/jobs/{id}/cancel & /retry", "POST", "Stops remaining items and deletes partial files, or retries only failed items."],
            ["/jobs/{id}/download & DELETE", "GET / DELETE", "Downloads all outputs + manifest.json as a ZIP, downloads 1 image, or deletes a job."],
        ],
        col_widths=[1.85, 0.95, 4.4],
        font_size=8.3,
    )

    # =========================================================================
    # PAGE 3: IMAGE PIPELINE & FILTERS
    # =========================================================================
    doc.add_page_break()
    add_heading_1(doc, "3. Image Pipeline & Filters")
    add_body(
        doc,
        "All image checks and filters live in backend/app/workers/image_worker.py. Both the live preview and full-size "
        "batch jobs call the exact same filter function (apply_pipeline_to_arrays) so preview results match the final logic.",
    )
    add_figure(
        doc,
        ASSETS / "fig2_pipeline_stages.png",
        width_in=7.1,
        max_height_in=1.8,
        caption="Figure 2: Real outputs from apply_pipeline_to_arrays() on sharp_edges.png (1–5) and transparent.png exported as JPEG (6).",
    )

    add_heading_2(doc, "How Images Are Handled Safely")
    add_bullet(doc, "Upload Validation: ", "Only JPEG, PNG, and WebP files up to 25 MB (200 MB per batch) and 12,000 px are accepted. Corrupt files show an error without crashing the batch.")
    add_bullet(doc, "EXIF Rotation Fixed Once: ", "ImageOps.exif_transpose() runs once when opening an image (for example, turning a 300x200 rotated photo into 200x300).")
    add_bullet(doc, "Colors & Transparency: ", "Pillow RGB is converted cleanly to OpenCV BGR. Transparent alpha is kept separate and resized along with the image.")
    add_bullet(doc, "PNG vs JPEG Export: ", "PNG keeps transparency. Because JPEG does not support transparency, transparent pixels are blended onto a white (#FFFFFF) background.")
    add_bullet(doc, "Duplicate Names & ZIP Manifest: ", "If two files share the same name (like photo.jpg and photo.png), the second becomes photo_2.png. The ZIP includes manifest.json listing original names, sizes, settings, status, and errors.")

    add_heading_2(doc, "The 7 Filters Included in PixelFlow")
    add_styled_table(
        doc,
        ["Filter", "Controls & Range", "Default", "How It Works"],
        [
            ["Grayscale", "On / Off", "Off", "Turns image into grayscale while keeping 3 channels so later steps still work."],
            ["Gaussian Blur", "Kernel: 1–31; Sigma: 0–10", "k=5, sigma=0", "Smooths the image. Only odd positive kernel numbers are allowed (even is rejected)."],
            ["Sharpen", "Amount: 0.0–3.0", "1.0", "Makes edges sharper using an unsharp mask and clips pixel values to 0–255."],
            ["Canny Edges", "Low: 0–254; High: 1–255", "50 / 150", "Converts to grayscale first, checks Low < High, and outputs 3-channel edges."],
            ["Brightness", "Delta: -100 to +100", "0", "Adds or subtracts brightness and clips values to 0–255 so colors never wrap around."],
            ["Contrast", "Factor: 0.2–3.0", "1.0", "Scales pixel contrast around 128 and clips values to 0–255."],
            ["Resize", "Width & Height (1–12000)", "1280x720", "Supports Lock Aspect & No Upscale; uses INTER_AREA to shrink and INTER_LINEAR to enlarge."],
        ],
        col_widths=[1.05, 1.75, 1.0, 3.4],
        font_size=8.3,
    )

    # =========================================================================
    # PAGE 4: BATCH EDITOR SCREEN
    # =========================================================================
    doc.add_page_break()
    add_heading_1(doc, "4. Batch Editor Screen")
    add_body(
        doc,
        "The Batch Editor is the main screen of PixelFlow. It uses a light background, teal buttons, and dark charcoal "
        "text. The active image sits in the center as the largest part of the screen, with the file list on the left "
        "and the filter settings on the right.",
    )
    add_figure(
        doc,
        ASSETS / "ui_batch_editor.png",
        width_in=7.1,
        max_height_in=4.3,
        caption="Figure 3: Screenshot of the live Batch Editor with 7 uploaded files, Edge Map preset preview, split divider, and completed 4-worker job.",
    )

    add_heading_2(doc, "What You Can Do on This Screen")
    add_bullet(doc, "Left Queue (ThumbnailQueue.tsx): ", "Drag-and-drop or choose files. Shows format, dimensions, file size, EXIF/Alpha tags, any error message, worker PID, milliseconds taken, and a Save button for each image.")
    add_bullet(doc, "Center Divider (BeforeAfterCanvas.tsx): ", "Drag the middle slider bar with the mouse, move it with Left/Right arrow keys, or press 'B' to switch between Split, After, and Before views.")
    add_bullet(doc, "Live Preview & Scale Note: ", "Moving a slider waits 220 ms before asking the backend for a preview (up to 960 px) and ignores outdated replies. It also warns that blur and edges can look slightly different at full size.")
    add_bullet(doc, "Presets, Freeze & Cancel (PipelineSettingsPanel.tsx): ", "Includes Document Cleanup, Edge Map, and Thumbnails presets plus custom presets saved in the browser. Settings lock while a job runs, and you can Cancel or Retry failed items.")

    # =========================================================================
    # PAGE 5: BENCHMARKS SCREEN & HOW TIMING WORKS
    # =========================================================================
    doc.add_page_break()
    add_heading_1(doc, "5. Benchmarks Screen & How Speed Is Measured")
    add_body(
        doc,
        "The Benchmarks tab tests Serial mode against Parallel pools (1, 2, 4, and 8 workers) using the exact same "
        "uploaded batch and filter settings. Each trial writes to its own separate folder and never runs two trials at the same time.",
    )

    add_styled_table(
        doc,
        ["What Is Measured", "How PixelFlow Measures It"],
        [
            ["Batch Time (time.perf_counter)", "Times reading images, applying filters, encoding, and writing to disk. Excludes upload, preview, ZIP, and pool setup."],
            ["Pool Startup Time", "Measured separately when creating ProcessPoolExecutor and running a quick ping_worker() check on each worker."],
            ["Warmup & Trial Order", "Runs 1 warmup round (excluded), then at least 3 measured rounds in alternating order (forward, reverse, forward) and takes the median."],
            ["Worker Cap Rules", "Caps workers by logical CPUs (12), batch size, and available RAM (300 MB per worker). Saves both requested and actual counts."],
            ["Speedup & Time Saved", "Speedup = Ts / Tp; Efficiency = 100 * Ts / (p * Tp); Time Saved = 100 * (Ts - Tp) / Ts (shows negative % if slower); Throughput = images / sec."],
            ["CPU & RAM (psutil)", "Samples backend + child processes every 50 ms. Normalized CPU% = total worker CPU% / 12 logical CPUs. RAM is shown in MiB."],
        ],
        col_widths=[1.7, 5.5],
        font_size=8.3,
    )

    add_figure(
        doc,
        ASSETS / "ui_benchmarks.png",
        width_in=7.1,
        max_height_in=4.5,
        caption="Figure 4: Screenshot of the Benchmarks tab after running Serial and 1, 2, 4 workers, showing summary cards, charts, PID overlap timeline, and CSV/Print buttons.",
    )

    # =========================================================================
    # PAGE 6: MEASURED TEST RESULTS
    # =========================================================================
    doc.add_page_break()
    add_heading_1(doc, "6. Measured Results: Batch Size, Image Size & Filter Cost")
    add_body(
        doc,
        "We ran scripts/run_benchmark_experiment.py on this laptop across batch sizes N = 2, 4, 8, and 16 images, "
        "two resolutions (640x480 and 1920x1080), and two pipelines: Cheap (Grayscale only) and Heavy (15x15 Gaussian Blur -> "
        "Sharpen -> Contrast -> Canny Edges). Each point is the median of 3 measured trials after 1 warmup.",
    )
    add_figure(
        doc,
        ASSETS / "fig5_scaling_grid.png",
        width_in=7.1,
        max_height_in=4.2,
        caption="Figure 5: Observed speedup across worker counts on Intel i7-10850H (6 cores / 12 logical CPUs) for all 4 test groups.",
    )

    exp_data = json.loads(EXP_JSON.read_text())
    table_rows = []
    label_map = {
        "low_res_640x480_cheap": "640x480 Cheap",
        "low_res_640x480_heavy": "640x480 Heavy",
        "high_res_1920x1080_cheap": "1080p Cheap",
        "high_res_1920x1080_heavy": "1080p Heavy",
    }
    for row in exp_data:
        if row["batch_size"] not in (2, 8, 16):
            continue
        ts = row["serial_median_s"]
        p1 = next(s for s in row["summaries"] if s["mode"] == "parallel" and s["req_w"] == 1)
        p4 = next(s for s in row["summaries"] if s["mode"] == "parallel" and s["req_w"] == 4)
        p8 = next(s for s in row["summaries"] if s["mode"] == "parallel" and s["req_w"] == 8)
        best = max([s for s in row["summaries"] if s["mode"] == "parallel"], key=lambda x: x["speedup"])
        table_rows.append([
            label_map[row["experiment"]],
            str(row["batch_size"]),
            f"{ts:.3f}s",
            f"{p1['median_s']:.3f}s ({p1['time_saved_pct']:+.1f}%)",
            f"{p4['median_s']:.3f}s (p={p4['act_w']})",
            f"{p8['median_s']:.3f}s (p={p8['act_w']})",
            f"{best['speedup']:.2f}x ({best['efficiency_pct']:.0f}% eff)",
            f"{best['peak_rss_mb']:.0f} MiB",
        ])

    add_heading_2(doc, "Observed Numbers (Batch Sizes N = 2, 8, and 16)")
    add_styled_table(
        doc,
        ["Test Group", "N", "Serial Ts", "p=1 (Saved)", "req=4", "req=8", "Best Speedup", "Peak RAM"],
        table_rows,
        col_widths=[1.05, 0.35, 0.72, 1.18, 0.95, 0.95, 1.2, 0.8],
        font_size=7.7,
    )

    # =========================================================================
    # PAGE 7: STARTUP TIME VS SPEEDUP & HISTORY SCREEN
    # =========================================================================
    doc.add_page_break()
    add_heading_1(doc, "7. What the Numbers Mean & History Screen")
    add_body(
        doc,
        "Comparing Serial time, Warmed Parallel time, and Cold-Start time (Pool Startup + Parallel Run) gives clear answers "
        "to our main question:",
    )
    add_bullet(doc, "Why 1 Parallel Worker (p=1) Can Be Slower: ", "In 640x480 Cheap (N=2), p=1 took 0.035s vs 0.032s Serial (-8.2% saved). In 1920x1080 Cheap (N=16), p=1 took 1.234s vs 1.119s Serial (-10.3% saved). Sending tasks between processes adds delay without adding another CPU core.")
    add_bullet(doc, "With an Already-Started Pool: ", "Using 2 or more workers beat Serial even at N=2 across all tests (1.43x to 1.80x faster), reaching up to 2.95x on 640x480 Cheap (N=8, p=7).")
    add_bullet(doc, "Including Windows Pool Startup (0.58s–0.94s): ", "For small cheap jobs (640x480 Grayscale, N=16 takes 0.264s in Serial), starting a pool takes longer than finishing serially. For heavy 1920x1080 jobs, N=16 takes 3.241s in Serial vs 1.727s + 0.828s startup = 2.555s with 8 workers—so Parallel wins from a cold start around N=8–16.")
    add_bullet(doc, "Why 8 Workers Do Not Give 8x Speed: ", "All workers share one laptop's memory bandwidth, CPU cache, and disk. On 1920x1080 Heavy (N=16), RAM reached 1,761 MiB and speedup leveled off around 1.88x.")

    add_figure(
        doc,
        ASSETS / "fig6_cold_vs_warm.png",
        width_in=7.0,
        max_height_in=2.70,
        caption="Figure 6: Serial time vs Warmed Parallel time vs Cold-Start time (Pool Startup + Run) for cheap small images vs heavy large images.",
    )

    add_figure(
        doc,
        ASSETS / "ui_history.png",
        width_in=7.0,
        max_height_in=2.60,
        caption="Figure 7: Screenshot of the History tab listing past jobs saved in SQLite (survives page refresh) with Open, ZIP, and Delete buttons.",
    )

    # =========================================================================
    # PAGE 8: TESTS, PROJECT FILES & VIVA SUMMARY
    # =========================================================================
    doc.add_page_break()
    add_heading_1(doc, "8. Tests Run, Project Files & Viva Summary")
    add_body(
        doc,
        "Every part of PixelFlow was tested after the final edits. All 14 automated tests and the frontend production "
        "build passed cleanly.",
    )
    add_styled_table(
        doc,
        ["Test / Check", "What It Tested", "Result"],
        [
            ["tests/test_pipeline.py (8 tests)", "EXIF rotation, RGB/BGR colors, PNG alpha vs JPEG white flatten, filter order, pixel clipping, invalid sliders, duplicate names, corrupt file.", "8 / 8 PASSED"],
            ["tests/test_api_and_parallel.py (5 tests)", "/health, /batches, /preview, exact pixel match between Serial and Parallel PNGs, cancel/retry/restart recovery, benchmark CSV, multipart + WebSocket.", "5 / 5 PASSED"],
            ["tests/test_browser_smoke.py (1 test)", "Real headless Chrome test on live app: upload 7 files, Edge Map preview, divider keys, parallel ZIP download, page refresh, cancel, Benchmarks charts, History.", "1 / 1 PASSED (14/14 total in 22.21s)"],
            ["Frontend Check & Build", "npm run typecheck (tsc -b --noEmit) and npm run build (Vite).", "0 errors; built in 7.64s"],
        ],
        col_widths=[1.85, 3.8, 1.55],
        font_size=8.3,
    )

    add_heading_2(doc, "Project Folders & Scripts")
    add_styled_table(
        doc,
        ["File / Folder", "Purpose"],
        [
            ["frontend/ & backend/app/", "React TypeScript UI (frontend) and FastAPI routes, services, and worker code (backend)."],
            ["tests/ & tests/fixtures/", "Reproducible test images (gradient, corners, transparent, sharp edges, EXIF, WebP, corrupt) and pytest files."],
            ["scripts/setup.ps1 & start.ps1", "PowerShell scripts to set up .venv/.env/npm and start both servers (127.0.0.1:8000 and 5173)."],
            ["docs/", "architecture.md, report.md, demo_script.md (5-min demo), viva_qa.md (10 questions), and this report."],
        ],
        col_widths=[2.0, 5.2],
        font_size=8.3,
    )

    add_heading_2(doc, "Simple Summary for Viva Defense")
    add_bullet(doc, "Why Processes Instead of Threads: ", "Python threads share one interpreter lock (GIL), while separate processes run Python and Pillow work on multiple CPU cores at the same time.")
    add_bullet(doc, "Why One Laptop Still Proves Parallelism: ", "This laptop has 6 physical cores (12 logical CPUs), so multiple OS processes really run together and show real speedup, startup overhead, and memory sharing limits.")
    add_bullet(doc, "Honest Limits: ", "Running on one laptop means workers share CPU cache, RAM speed, and one SSD, and Windows 'spawn' startup (~0.6–0.9s) makes tiny jobs faster in Serial mode.")

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT_DOCX)
    print(f"Saved easy DOCX report to {OUT_DOCX}")
    return OUT_DOCX


if __name__ == "__main__":
    build_docx()
