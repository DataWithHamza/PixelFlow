from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment or .env."""

    model_config = SettingsConfigDict(
        env_prefix="PIXEFLOW_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    data_dir: Path = Path("data")
    max_file_bytes: int = 26_214_400  # 25 MB
    max_batch_bytes: int = 209_715_200  # 200 MB
    max_image_pixels: int = 100_000_000  # 100 MP
    max_dimension: int = 12_000
    retention_hours: int = 24
    worker_ram_mb: int = 300
    preview_max_side: int = 960

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_data_dir(self) -> Path:
        return self.data_dir.resolve()

    @property
    def uploads_dir(self) -> Path:
        return self.resolved_data_dir / "uploads"

    @property
    def jobs_dir(self) -> Path:
        return self.resolved_data_dir / "jobs"

    @property
    def db_path(self) -> Path:
        return self.resolved_data_dir / "pixelflow.db"


settings = Settings()
