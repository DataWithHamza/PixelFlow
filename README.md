# PixelFlow — Parallel Image Processing System

PixelFlow is a local-first Parallel Image Processing System built for Parallel and Distributed Computing coursework. It lets users inspect multi-image batches, build ordered OpenCV/Pillow filter pipelines with live before/after previews, execute jobs serially or across a Windows-safe `ProcessPoolExecutor`, and run controlled multi-trial scaling benchmarks.

## Tech Stack

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons
- **Backend:** FastAPI, Uvicorn (1 worker, no reload), OpenCV Headless, NumPy, Pillow, psutil, SQLite (WAL)
- **Target Environment:** Windows 10/11 laptop, Python 3.11+ (verified on Python 3.14.6), Node.js LTS (verified on v24.19.0)

## Quick Setup (PowerShell)

```powershell
# 1. Clone / enter the project directory
Set-Location D:\PixelFlow

# 2. Run automated setup (creates .env, .venv, installs Python & npm packages)
.\scripts\setup.ps1
```

Manual setup alternative:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\pip.exe install -r backend\requirements.txt
Set-Location frontend
npm ci
```

## Running the Application

```powershell
# Launch both backend (127.0.0.1:8000) and frontend (127.0.0.1:5173)
.\scripts\start.ps1
```

Or in two separate PowerShell terminals:

```powershell
# Terminal 1 — Backend (guarded spawn launcher, 1 Uvicorn process)
Set-Location D:\PixelFlow
.\.venv\Scripts\python.exe backend\run.py

# Terminal 2 — Frontend
Set-Location D:\PixelFlow\frontend
npm run dev
```

- **Frontend URL:** `http://127.0.0.1:5173`
- **Backend API & Docs:** `http://127.0.0.1:8000/docs`
- **Shutdown:** Press `Enter` in the `start.ps1` window or `Ctrl+C` in each terminal.

## Environment Variables (`.env`)

| Variable | Default | Description |
| --- | --- | --- |
| `PIXEFLOW_HOST` | `127.0.0.1` | Localhost bind address |
| `PIXEFLOW_PORT` | `8000` | Backend HTTP/WS port |
| `PIXEFLOW_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed browser origins |
| `PIXEFLOW_DATA_DIR` | `data` | Directory for uploads, job outputs, and SQLite DB |
| `PIXEFLOW_MAX_FILE_BYTES` | `26214400` | Max single image upload size (25 MB) |
| `PIXEFLOW_MAX_BATCH_BYTES` | `209715200` | Max batch upload size (200 MB) |
| `PIXEFLOW_MAX_IMAGE_PIXELS` | `100000000` | Decompression bomb pixel limit (100 MP) |
| `PIXEFLOW_MAX_DIMENSION` | `12000` | Max width or height in pixels |
| `PIXEFLOW_RETENTION_HOURS` | `24` | Auto-cleanup window for stored jobs/uploads |
| `PIXEFLOW_WORKER_RAM_MB` | `300` | Estimated RAM budget per worker for pool capping |

## Running Tests & Builds

```powershell
# Backend unit & API integration tests
Set-Location D:\PixelFlow
.\.venv\Scripts\python.exe -m pytest tests -v

# Frontend typecheck & production build
Set-Location D:\PixelFlow\frontend
npm run typecheck
npm run build
```

## API Endpoints

- `GET /health` — Hardware specs, versions, and active job count
- `POST /batches` — Multi-file upload & inspection (EXIF, dimensions, format, alpha, errors)
- `POST /preview` — Live downscaled before/after preview through the same backend pipeline
- `POST /jobs` — Create `serial`, `parallel`, or `benchmark` job (JSON `batch_id` or multipart)
- `GET /jobs` / `GET /jobs/{id}` — List history or get full job/item status & benchmark report
- `POST /jobs/{id}/cancel` — Graceful cancellation and partial output cleanup
- `POST /jobs/{id}/retry` — Retry failed/cancelled items without recomputing completed items
- `GET /jobs/{id}/download` — ZIP of successful outputs + `manifest.json`
- `GET /jobs/{id}/items/{item_id}/download` — Download a single output image
- `GET /jobs/{id}/benchmark/csv` — Raw trial benchmark measurements as CSV
- `DELETE /jobs/{id}` — Remove job metadata and generated files
- `WS /ws/jobs/{id}` — Live progress stream (with automatic HTTP polling fallback)

## Troubleshooting

- **Backend fails to connect (`Backend disconnected` badge):** Verify `backend\run.py` is running on port `8000` and `.env` allows `http://127.0.0.1:5173`.
- **Port already in use:** Stop existing Python/Node processes (`Get-Process python,node`) or change `PIXEFLOW_PORT` / Vite port.
- **Large image rejected:** Check `PIXEFLOW_MAX_FILE_BYTES` and `PIXEFLOW_MAX_DIMENSION` in `.env`.
- **Python 3.11 vs 3.14:** `backend\requirements.txt` uses version markers so prebuilt wheels install cleanly on both Python 3.11 and 3.14.

## Documentation

- [Architecture](docs/architecture.md)
- [Benchmark Report](docs/report.md)
- [5-Minute Demo Script](docs/demo_script.md)
- [Viva Q&A (10 Questions)](docs/viva_qa.md)
