from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import settings
from app.main import create_app
from app.services.storage import Database


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    app = create_app()
    with TestClient(app) as tc:
        yield tc


def _upload_sample_batch(client: TestClient, fixtures_dir: dict[str, Path], include_corrupt: bool = False) -> dict:
    file_keys = ["gradient", "colored_corners", "transparent", "sharp_edges", "exif_rotated", "webp"]
    files = []
    for k in file_keys:
        p = fixtures_dir[k]
        mime = "image/png" if p.suffix == ".png" else ("image/webp" if p.suffix == ".webp" else "image/jpeg")
        files.append(("files", (p.name, p.read_bytes(), mime)))
    # Add duplicate basename to verify collision-free output names
    dup = fixtures_dir["gradient"]
    files.append(("files", (dup.name, dup.read_bytes(), "image/png")))
    if include_corrupt:
        c = fixtures_dir["corrupt"]
        files.append(("files", (c.name, c.read_bytes(), "image/jpeg")))

    res = client.post("/batches", files=files)
    assert res.status_code == 200, res.text
    return res.json()


def _wait_for_job(client: TestClient, job_id: str, timeout_s: float = 30.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = client.get(f"/jobs/{job_id}")
        assert r.status_code == 200
        data = r.json()
        if data["status"] in ("completed", "failed", "cancelled", "interrupted"):
            return data
        time.sleep(0.1)
    raise AssertionError(f"Job {job_id} did not finish within {timeout_s}s")


def test_health_and_batch_validation(client: TestClient, fixtures_dir: dict[str, Path]) -> None:
    h = client.get("/health")
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "ok"
    assert body["logical_cpus"] >= 1

    batch = _upload_sample_batch(client, fixtures_dir, include_corrupt=True)
    assert batch["valid_files"] == 7
    assert batch["invalid_files"] == 1
    corrupt_item = [it for it in batch["items"] if not it["valid"]][0]
    assert corrupt_item["original_filename"] == "corrupt.jpg"
    assert corrupt_item["error"]

    # Live preview endpoint
    first_valid = [it for it in batch["items"] if it["valid"]][0]
    prev = client.post(
        "/preview",
        json={
            "batch_id": batch["batch_id"],
            "item_id": first_valid["item_id"],
            "pipeline": {
                "steps": [
                    {"id": "s1", "type": "grayscale", "enabled": True, "params": {}},
                    {"id": "s2", "type": "canny", "enabled": True, "params": {"low_threshold": 50, "high_threshold": 150}},
                ],
                "export": {"format": "png", "jpeg_quality": 90},
            },
        },
    )
    assert prev.status_code == 200, prev.text
    pdata = prev.json()
    assert pdata["before_data_url"].startswith("data:image/png;base64,")
    assert pdata["after_data_url"].startswith("data:image/png;base64,")


def test_serial_vs_parallel_exact_pixel_equivalence_and_zip(
    client: TestClient, fixtures_dir: dict[str, Path]
) -> None:
    batch = _upload_sample_batch(client, fixtures_dir, include_corrupt=False)
    pipeline = {
        "steps": [
            {"id": "s1", "type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 5, "sigma": 1.0}},
            {"id": "s2", "type": "sharpen", "enabled": True, "params": {"amount": 0.8}},
            {"id": "s3", "type": "contrast", "enabled": True, "params": {"factor": 1.2}},
            {"id": "s4", "type": "resize", "enabled": True, "params": {"width": 320, "height": 240, "lock_aspect": True, "no_upscale": True}},
        ],
        "export": {"format": "png", "jpeg_quality": 90},
    }

    r_serial = client.post(
        "/jobs",
        json={"batch_id": batch["batch_id"], "mode": "serial", "workers": 1, "pipeline": pipeline},
    )
    assert r_serial.status_code == 202
    serial_job = _wait_for_job(client, r_serial.json()["job_id"])
    assert serial_job["status"] == "completed"
    assert serial_job["completed_count"] == 7

    r_par = client.post(
        "/jobs",
        json={"batch_id": batch["batch_id"], "mode": "parallel", "workers": 2, "pipeline": pipeline},
    )
    assert r_par.status_code == 202
    par_job = _wait_for_job(client, r_par.json()["job_id"])
    assert par_job["status"] == "completed"
    assert par_job["completed_count"] == 7

    # Verify original upload order preserved
    assert [it["order_index"] for it in par_job["items"]] == list(range(7))

    # Download both ZIPs and compare decoded PNG pixels exactly
    z_serial = client.get(f"/jobs/{serial_job['job_id']}/download")
    z_par = client.get(f"/jobs/{par_job['job_id']}/download")
    assert z_serial.status_code == 200
    assert z_par.status_code == 200

    with zipfile.ZipFile(io.BytesIO(z_serial.content)) as zfs, zipfile.ZipFile(
        io.BytesIO(z_par.content)
    ) as zfp:
        manifest_s = json.loads(zfs.read("manifest.json"))
        manifest_p = json.loads(zfp.read("manifest.json"))
        assert len(manifest_s["items"]) == 7
        assert len(manifest_p["items"]) == 7

        out_names_s = sorted(n for n in zfs.namelist() if n.startswith("outputs/"))
        out_names_p = sorted(n for n in zfp.namelist() if n.startswith("outputs/"))
        assert out_names_s == out_names_p
        assert len(out_names_s) == 7  # duplicate gradient.png yielded distinct output name

        for name in out_names_s:
            arr_s = np.asarray(Image.open(io.BytesIO(zfs.read(name))))
            arr_p = np.asarray(Image.open(io.BytesIO(zfp.read(name))))
            assert np.array_equal(arr_s, arr_p), f"Pixel mismatch for {name}"

    # Verify single item download without recomputation
    first_item = par_job["items"][0]
    single = client.get(f"/jobs/{par_job['job_id']}/items/{first_item['item_id']}/download")
    assert single.status_code == 200
    assert len(single.content) > 0

    # Verify delete cleans up job
    del_res = client.delete(f"/jobs/{par_job['job_id']}")
    assert del_res.status_code == 200
    assert client.get(f"/jobs/{par_job['job_id']}").status_code == 404


def test_job_cancellation_and_retry_and_interrupted_recovery(
    client: TestClient, fixtures_dir: dict[str, Path]
) -> None:
    # Create a batch with 8 sharp_edges images so cancellation can catch it mid-flight
    files = []
    p = fixtures_dir["sharp_edges"]
    for i in range(8):
        files.append(("files", (f"img_{i}.png", p.read_bytes(), "image/png")))
    batch = client.post("/batches", files=files).json()

    pipeline = {
        "steps": [
            {"id": "s1", "type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 15, "sigma": 3.0}},
            {"id": "s2", "type": "canny", "enabled": True, "params": {"low_threshold": 50, "high_threshold": 150}},
        ],
        "export": {"format": "png", "jpeg_quality": 90},
    }
    r = client.post(
        "/jobs",
        json={"batch_id": batch["batch_id"], "mode": "serial", "workers": 1, "pipeline": pipeline},
    )
    job_id = r.json()["job_id"]
    c = client.post(f"/jobs/{job_id}/cancel")
    assert c.status_code == 200
    finished = _wait_for_job(client, job_id)
    assert finished["status"] in ("cancelled", "completed")

    if finished["status"] == "cancelled":
        # Verify partial outputs removed
        out_dir = settings.jobs_dir / job_id / "outputs"
        assert not any(out_dir.iterdir())
        # Retry cancelled items
        retried = client.post(f"/jobs/{job_id}/retry")
        assert retried.status_code == 200
        done = _wait_for_job(client, job_id)
        assert done["status"] == "completed"
        assert done["completed_count"] == 8

    # Verify interrupted job detection on DB restart
    db = Database(settings.db_path)
    db.update_job(job_id, status="running")
    marked = db.mark_interrupted_jobs()
    assert marked >= 1
    assert db.get_job(job_id)["status"] == "interrupted"


def test_benchmark_mode_and_csv_export(
    client: TestClient, fixtures_dir: dict[str, Path]
) -> None:
    batch = _upload_sample_batch(client, fixtures_dir, include_corrupt=False)
    r = client.post(
        "/jobs",
        json={
            "batch_id": batch["batch_id"],
            "mode": "benchmark",
            "workers": 2,
            "pipeline": {
                "steps": [
                    {"id": "s1", "type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 5, "sigma": 1.0}},
                    {"id": "s2", "type": "canny", "enabled": True, "params": {"low_threshold": 50, "high_threshold": 150}},
                ],
                "export": {"format": "png", "jpeg_quality": 90},
            },
            "benchmark": {"worker_counts": [1, 2], "trials": 3, "warmup": True},
        },
    )
    assert r.status_code == 202
    job = _wait_for_job(client, r.json()["job_id"], timeout_s=60.0)
    assert job["status"] == "completed"
    report = job["benchmark_report"]
    assert report is not None
    assert report["serial_median_seconds"] > 0
    assert len(report["summaries"]) == 3  # serial, p=1, p=2
    assert len(report["worker_spans"]) > 0

    csv_res = client.get(f"/jobs/{job['job_id']}/benchmark/csv")
    assert csv_res.status_code == 200
    assert "elapsed_seconds" in csv_res.text


def test_multipart_post_jobs_websocket_and_invalid_settings(
    client: TestClient, fixtures_dir: dict[str, Path]
) -> None:
    p = fixtures_dir["sharp_edges"]

    # Invalid blur kernel (even) should return 422
    bad_res = client.post(
        "/jobs",
        files=[("files", (p.name, p.read_bytes(), "image/png"))],
        data={
            "mode": "serial",
            "workers": "1",
            "pipeline": json.dumps(
                {
                    "steps": [
                        {"id": "b1", "type": "gaussian_blur", "enabled": True, "params": {"kernel_size": 4, "sigma": 1.0}}
                    ],
                    "export": {"format": "png", "jpeg_quality": 90},
                }
            ),
        },
    )
    assert bad_res.status_code == 422

    # Valid direct multipart POST /jobs + WebSocket progress
    good_res = client.post(
        "/jobs",
        files=[
            ("files", ("a.png", p.read_bytes(), "image/png")),
            ("files", ("b.png", p.read_bytes(), "image/png")),
        ],
        data={
            "mode": "parallel",
            "workers": "2",
            "pipeline": json.dumps(
                {
                    "steps": [
                        {"id": "g1", "type": "grayscale", "enabled": True, "params": {}},
                    ],
                    "export": {"format": "jpeg", "jpeg_quality": 85},
                }
            ),
        },
    )
    assert good_res.status_code == 202
    job_id = good_res.json()["job_id"]

    statuses = []
    with client.websocket_connect(f"/ws/jobs/{job_id}") as ws:
        for _ in range(20):
            msg = ws.receive_json()
            if msg.get("type") == "job_update":
                st = msg["job"]["status"]
                statuses.append(st)
                if st in ("completed", "failed", "cancelled", "interrupted"):
                    break
    assert statuses[-1] == "completed"

