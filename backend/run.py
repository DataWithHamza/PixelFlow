from __future__ import annotations

import multiprocessing
import sys
from pathlib import Path

import uvicorn

# Ensure backend/ is on sys.path when launched from repo root
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings


def main() -> None:
    """Guarded launcher for Windows-safe spawn multiprocessing with one Uvicorn worker."""
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        workers=1,
        log_level="info",
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
