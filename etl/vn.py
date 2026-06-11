"""Fetch VN-Index từ vnstock."""

import logging
from datetime import date, timedelta

from vnstock import Quote

log = logging.getLogger(__name__)


def fetch_vnindex(days_back: int = 7) -> list[dict]:
    """Kéo VN-Index đóng cửa theo ngày. Lỗi vnstock không làm chết job ETL."""
    start = (date.today() - timedelta(days=days_back)).isoformat()
    end = date.today().isoformat()
    try:
        quote = Quote(symbol="VNINDEX", source="VCI", show_log=False)
        df = quote.history(start=start, end=end, interval="1D")
    except Exception:
        log.exception("Lỗi fetch vnstock VNINDEX")
        return []
    if df is None or df.empty:
        log.warning("vnstock VNINDEX: không có dữ liệu")
        return []

    rows = [
        {"indicator_code": "VNINDEX", "obs_date": t.date(), "value": float(c), "source": "vnstock"}
        for t, c in zip(df["time"], df["close"])
    ]
    log.info("vnstock VNINDEX: %d điểm dữ liệu", len(rows))
    return rows
