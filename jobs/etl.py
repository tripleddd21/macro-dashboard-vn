"""Job ETL: kéo data từ nguồn và upsert vào observations (idempotent).

Chạy:
    python -m jobs.etl --mode daily      # FRED (FEDFUNDS, CPI, DGS10) + tính CPI YoY
    python -m jobs.etl --mode intraday   # yfinance (DXY, vàng, USD/VND) + vnstock (VN-Index)
"""

import argparse
import logging
import sys

import pandas as pd
from sqlalchemy import Engine, select

from db import get_engine, init_db
from db.schema import observations
from db.seed import INDICATORS
from db.schema import indicators as indicators_table
from db.upsert import count_rows, upsert
from etl.fred import fetch_fred
from etl.market import fetch_market
from etl.transforms import compute_yoy
from etl.vn import fetch_vnindex

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("jobs.etl")


def derive_cpi_yoy(engine: Engine) -> list[dict]:
    """Đọc CPI_RAW từ DB, tính YoY, trả về rows CPI_YOY để upsert."""
    with engine.connect() as conn:
        result = conn.execute(
            select(observations.c.obs_date, observations.c.value)
            .where(observations.c.indicator_code == "CPI_RAW")
            .order_by(observations.c.obs_date)
        ).all()
    if not result:
        return []
    series = pd.Series(
        [float(v) for _, v in result],
        index=pd.to_datetime([str(d) for d, _ in result]),
    )
    yoy = compute_yoy(series)
    return [
        {"indicator_code": "CPI_YOY", "obs_date": d.date(), "value": round(v, 4), "source": "derived"}
        for d, v in yoy.items()
    ]


def run(mode: str) -> int:
    engine = get_engine()
    init_db(engine)
    upsert(engine, indicators_table, INDICATORS)  # đảm bảo danh mục luôn đủ (idempotent)

    before = count_rows(engine, observations)
    sources_ok = 0

    if mode == "daily":
        rows = fetch_fred()
        if rows:
            upsert(engine, observations, rows)
            sources_ok += 1
        yoy_rows = derive_cpi_yoy(engine)
        if yoy_rows:
            upsert(engine, observations, yoy_rows)
            log.info("CPI_YOY: %d điểm dữ liệu (derived)", len(yoy_rows))
    elif mode == "intraday":
        for rows in (fetch_market(), fetch_vnindex()):
            if rows:
                upsert(engine, observations, rows)
                sources_ok += 1
    else:
        raise ValueError(f"mode không hợp lệ: {mode}")

    after = count_rows(engine, observations)
    log.info("ETL %s xong: %d bản ghi mới (tổng %d)", mode, after - before, after)

    if sources_ok == 0:
        log.error("Toàn bộ nguồn %s đều fail hoặc không có data", mode)
        return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Job ETL macro dashboard")
    parser.add_argument("--mode", choices=["daily", "intraday"], required=True)
    args = parser.parse_args()
    sys.exit(run(args.mode))


if __name__ == "__main__":
    main()
