"""Fetch giá thị trường từ yfinance: DXY, vàng, USD/VND."""

import logging

import yfinance as yf

log = logging.getLogger(__name__)

# indicator_code -> ticker yfinance
YF_TICKERS = {
    "DXY": "DX-Y.NYB",
    "GOLD": "GC=F",
    "USDVND": "VND=X",
}


def fetch_market(period: str = "7d") -> list[dict]:
    """Kéo giá đóng cửa theo ngày. Mỗi ticker fail riêng lẻ không làm chết job."""
    rows: list[dict] = []
    for code, ticker in YF_TICKERS.items():
        try:
            hist = yf.Ticker(ticker).history(period=period, interval="1d")
        except Exception:
            log.exception("Lỗi fetch yfinance %s (%s)", code, ticker)
            continue
        if hist.empty:
            log.warning("yfinance %s (%s): không có dữ liệu", code, ticker)
            continue
        closes = hist["Close"].dropna()
        rows.extend(
            {"indicator_code": code, "obs_date": d.date(), "value": float(v), "source": "yfinance"}
            for d, v in closes.items()
        )
        log.info("yfinance %s: %d điểm dữ liệu", code, len(closes))
    return rows
