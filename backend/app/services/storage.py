from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.config import settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """SQLite coordinator persistence layer (single-writer coordinator model)."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS batches (
                    batch_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    items_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    batch_id TEXT,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    requested_workers INTEGER NOT NULL,
                    actual_workers INTEGER NOT NULL,
                    worker_cap_reason TEXT,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    elapsed_seconds REAL,
                    pool_startup_seconds REAL,
                    pipeline_json TEXT NOT NULL,
                    benchmark_config_json TEXT,
                    benchmark_report_json TEXT,
                    error TEXT
                );

                CREATE TABLE IF NOT EXISTS job_items (
                    job_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    order_index INTEGER NOT NULL,
                    original_filename TEXT NOT NULL,
                    output_filename TEXT NOT NULL,
                    input_path TEXT NOT NULL,
                    output_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    input_width INTEGER,
                    input_height INTEGER,
                    output_width INTEGER,
                    output_height INTEGER,
                    input_bytes INTEGER NOT NULL DEFAULT 0,
                    output_bytes INTEGER NOT NULL DEFAULT 0,
                    has_alpha INTEGER NOT NULL DEFAULT 0,
                    worker_pid INTEGER,
                    started_offset_ms REAL,
                    ended_offset_ms REAL,
                    duration_ms REAL,
                    error TEXT,
                    PRIMARY KEY (job_id, item_id),
                    FOREIGN KEY (job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
                );
                """
            )

    def mark_interrupted_jobs(self) -> int:
        """Mark any queued or running jobs as interrupted after server restart."""
        now = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = 'interrupted',
                    completed_at = COALESCE(completed_at, ?),
                    error = COALESCE(error, 'Server restarted while job was active.')
                WHERE status IN ('queued', 'running')
                """,
                (now,),
            )
            conn.execute(
                """
                UPDATE job_items
                SET status = 'cancelled',
                    error = COALESCE(error, 'Interrupted by server restart.')
                WHERE status IN ('pending', 'active')
                  AND job_id IN (SELECT job_id FROM jobs WHERE status = 'interrupted')
                """
            )
            return cur.rowcount

    def save_batch(self, batch_id: str, created_at: str, items: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO batches (batch_id, created_at, items_json) VALUES (?, ?, ?)",
                (batch_id, created_at, json.dumps(items)),
            )

    def get_batch(self, batch_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT batch_id, created_at, items_json FROM batches WHERE batch_id = ?",
                (batch_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                "batch_id": row["batch_id"],
                "created_at": row["created_at"],
                "items": json.loads(row["items_json"]),
            }

    def create_job(
        self,
        job_id: str,
        batch_id: str | None,
        mode: str,
        status: str,
        requested_workers: int,
        actual_workers: int,
        worker_cap_reason: str | None,
        created_at: str,
        pipeline: dict[str, Any],
        benchmark_config: dict[str, Any] | None,
        items: list[dict[str, Any]],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, batch_id, mode, status, requested_workers, actual_workers,
                    worker_cap_reason, created_at, pipeline_json, benchmark_config_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    batch_id,
                    mode,
                    status,
                    requested_workers,
                    actual_workers,
                    worker_cap_reason,
                    created_at,
                    json.dumps(pipeline),
                    json.dumps(benchmark_config) if benchmark_config else None,
                ),
            )
            for item in items:
                conn.execute(
                    """
                    INSERT INTO job_items (
                        job_id, item_id, order_index, original_filename, output_filename,
                        input_path, output_path, status, input_width, input_height,
                        input_bytes, has_alpha
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        item["item_id"],
                        item["order_index"],
                        item["original_filename"],
                        item["output_filename"],
                        item["input_path"],
                        item["output_path"],
                        item.get("status", "pending"),
                        item.get("input_width"),
                        item.get("input_height"),
                        item.get("input_bytes", 0),
                        1 if item.get("has_alpha") else 0,
                    ),
                )

    def update_job(self, job_id: str, **fields: Any) -> None:
        if not fields:
            return
        allowed = {
            "status",
            "actual_workers",
            "worker_cap_reason",
            "started_at",
            "completed_at",
            "elapsed_seconds",
            "pool_startup_seconds",
            "benchmark_report_json",
            "error",
        }
        assignments = []
        values = []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(f"Unexpected job field: {k}")
            assignments.append(f"{k} = ?")
            values.append(v)
        values.append(job_id)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE jobs SET {', '.join(assignments)} WHERE job_id = ?",
                values,
            )

    def update_job_item(self, job_id: str, item_id: str, **fields: Any) -> None:
        if not fields:
            return
        allowed = {
            "status",
            "input_width",
            "input_height",
            "output_width",
            "output_height",
            "input_bytes",
            "output_bytes",
            "has_alpha",
            "worker_pid",
            "started_offset_ms",
            "ended_offset_ms",
            "duration_ms",
            "error",
        }
        assignments = []
        values = []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(f"Unexpected job_item field: {k}")
            assignments.append(f"{k} = ?")
            if k == "has_alpha" and isinstance(v, bool):
                v = 1 if v else 0
            values.append(v)
        values.extend([job_id, item_id])
        with self._connect() as conn:
            conn.execute(
                f"UPDATE job_items SET {', '.join(assignments)} WHERE job_id = ? AND item_id = ?",
                values,
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            item_rows = conn.execute(
                "SELECT * FROM job_items WHERE job_id = ? ORDER BY order_index ASC",
                (job_id,),
            ).fetchall()

        items = [dict(r) for r in item_rows]
        for it in items:
            it["has_alpha"] = bool(it["has_alpha"])
        return {
            "job_id": row["job_id"],
            "batch_id": row["batch_id"],
            "mode": row["mode"],
            "status": row["status"],
            "requested_workers": row["requested_workers"],
            "actual_workers": row["actual_workers"],
            "worker_cap_reason": row["worker_cap_reason"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "elapsed_seconds": row["elapsed_seconds"],
            "pool_startup_seconds": row["pool_startup_seconds"],
            "pipeline": json.loads(row["pipeline_json"]),
            "benchmark_config": (
                json.loads(row["benchmark_config_json"])
                if row["benchmark_config_json"]
                else None
            ),
            "benchmark_report": (
                json.loads(row["benchmark_report_json"])
                if row["benchmark_report_json"]
                else None
            ),
            "error": row["error"],
            "items": items,
        }

    def list_jobs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT j.*,
                    COUNT(i.item_id) AS total_items,
                    SUM(CASE WHEN i.status = 'completed' THEN 1 ELSE 0 END) AS completed_count,
                    SUM(CASE WHEN i.status = 'failed' THEN 1 ELSE 0 END) AS failed_count
                FROM jobs j
                LEFT JOIN job_items i ON j.job_id = i.job_id
                GROUP BY j.job_id
                ORDER BY j.created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        results = []
        for r in rows:
            pipeline = json.loads(r["pipeline_json"])
            results.append(
                {
                    "job_id": r["job_id"],
                    "mode": r["mode"],
                    "status": r["status"],
                    "requested_workers": r["requested_workers"],
                    "actual_workers": r["actual_workers"],
                    "created_at": r["created_at"],
                    "completed_at": r["completed_at"],
                    "elapsed_seconds": r["elapsed_seconds"],
                    "total_items": r["total_items"] or 0,
                    "completed_count": r["completed_count"] or 0,
                    "failed_count": r["failed_count"] or 0,
                    "export_format": pipeline.get("export", {}).get("format", "png"),
                    "step_names": [
                        s["type"] for s in pipeline.get("steps", []) if s.get("enabled", True)
                    ],
                }
            )
        return results

    def delete_job(self, job_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
            deleted = cur.rowcount > 0
        job_dir = settings.jobs_dir / job_id
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)
        return deleted

    def cleanup_expired_media(self, retention_hours: int | None = None) -> dict[str, int]:
        hours = retention_hours if retention_hours is not None else settings.retention_hours
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        removed_jobs = 0
        removed_batches = 0

        with self._connect() as conn:
            old_jobs = conn.execute(
                """
                SELECT job_id FROM jobs
                WHERE created_at < ? AND status NOT IN ('queued', 'running')
                """,
                (cutoff,),
            ).fetchall()
            for r in old_jobs:
                jid = r["job_id"]
                conn.execute("DELETE FROM jobs WHERE job_id = ?", (jid,))
                jdir = settings.jobs_dir / jid
                if jdir.exists():
                    shutil.rmtree(jdir, ignore_errors=True)
                removed_jobs += 1

            old_batches = conn.execute(
                "SELECT batch_id FROM batches WHERE created_at < ?",
                (cutoff,),
            ).fetchall()
            for r in old_batches:
                bid = r["batch_id"]
                in_use = conn.execute(
                    "SELECT 1 FROM jobs WHERE batch_id = ? AND status IN ('queued', 'running')",
                    (bid,),
                ).fetchone()
                if in_use:
                    continue
                conn.execute("DELETE FROM batches WHERE batch_id = ?", (bid,))
                bdir = settings.uploads_dir / bid
                if bdir.exists():
                    shutil.rmtree(bdir, ignore_errors=True)
                removed_batches += 1

        return {"removed_jobs": removed_jobs, "removed_batches": removed_batches}
