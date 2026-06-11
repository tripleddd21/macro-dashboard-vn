"""Kết nối database: SQLite local (mặc định) hoặc Supabase Postgres qua DATABASE_URL."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine

load_dotenv()

# Thư mục gốc dự án (cha của thư mục db/)
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def get_database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    # Mặc định: SQLite local cho dev
    data_dir = PROJECT_ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    return f"sqlite:///{data_dir / 'local.db'}"


def get_engine(url: str | None = None) -> Engine:
    return create_engine(url or get_database_url())


def init_db(engine: Engine) -> None:
    """Tạo các bảng nếu chưa có (idempotent)."""
    from db.schema import metadata

    metadata.create_all(engine)
