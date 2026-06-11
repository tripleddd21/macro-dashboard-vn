"""Tạo schema + seed danh mục chỉ số. Chạy: python -m db.seed (idempotent)."""

import logging

from db import get_engine, init_db
from db.schema import indicators
from db.upsert import upsert

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# Danh mục chỉ số MVP theo spec mục 4
INDICATORS = [
    {"code": "FEDFUNDS", "name_vi": "Lãi suất Fed", "source": "fred", "source_id": "FEDFUNDS", "frequency": "monthly", "unit": "%"},
    {"code": "CPI_RAW", "name_vi": "CPI Mỹ (chỉ số gốc)", "source": "fred", "source_id": "CPIAUCSL", "frequency": "monthly", "unit": "index"},
    {"code": "CPI_YOY", "name_vi": "Lạm phát Mỹ (YoY)", "source": "derived", "source_id": "CPIAUCSL", "frequency": "monthly", "unit": "%"},
    {"code": "DGS10", "name_vi": "Lợi suất 10Y Mỹ", "source": "fred", "source_id": "DGS10", "frequency": "daily", "unit": "%"},
    {"code": "DXY", "name_vi": "Chỉ số USD (DXY)", "source": "yfinance", "source_id": "DX-Y.NYB", "frequency": "intraday", "unit": "index"},
    {"code": "GOLD", "name_vi": "Giá vàng thế giới", "source": "yfinance", "source_id": "GC=F", "frequency": "intraday", "unit": "USD/oz"},
    {"code": "USDVND", "name_vi": "Tỷ giá USD/VND", "source": "yfinance", "source_id": "VND=X", "frequency": "intraday", "unit": "VND"},
    {"code": "VNINDEX", "name_vi": "VN-Index", "source": "vnstock", "source_id": "VNINDEX", "frequency": "intraday", "unit": "điểm"},
]


def main() -> None:
    engine = get_engine()
    init_db(engine)
    n = upsert(engine, indicators, INDICATORS)
    log.info("Đã tạo schema và seed %d chỉ số vào %s", n, engine.url)


if __name__ == "__main__":
    main()
