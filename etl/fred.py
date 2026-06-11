"""Fetch series macro Mỹ từ FRED (source of truth cho data Mỹ)."""

import logging
import os

import pandas as pd
from fredapi import Fred

log = logging.getLogger(__name__)

# indicator_code -> FRED series ID
FRED_SERIES = {
    "FEDFUNDS": "FEDFUNDS",
    "CPI_RAW": "CPIAUCSL",
    "DGS10": "DGS10",
}

START_DATE = "2000-01-01"


def fetch_fred(api_key: str | None = None) -> list[dict]:
    """Kéo toàn bộ series FRED từ 2000 đến nay, trả về rows chuẩn cho upsert.

    Trả về [] và log warning nếu thiếu FRED_API_KEY.
    """
    api_key = api_key or os.getenv("FRED_API_KEY", "").strip()
    if not api_key:
        log.warning("Thiếu FRED_API_KEY — bỏ qua nguồn FRED")
        return []

    fred = Fred(api_key=api_key)
    rows: list[dict] = []
    for code, series_id in FRED_SERIES.items():
        try:
            s = fred.get_series(series_id, observation_start=START_DATE)
        except Exception:
            log.exception("Lỗi fetch FRED %s (%s)", code, series_id)
            continue
        s = s.dropna()
        rows.extend(
            {"indicator_code": code, "obs_date": d.date(), "value": float(v), "source": "fred"}
            for d, v in s.items()
        )
        log.info("FRED %s: %d điểm dữ liệu", code, len(s))
    return rows
