"""Test pipeline forecast end-to-end với data synthetic (~72 điểm tháng).

Cấu hình backtest thu nhỏ để chạy nhanh trong CI (3 lần fit Prophet).
"""

import math
from datetime import date

import pytest
from sqlalchemy import select

from db.schema import backtest_metrics, forecasts, observations
from db.upsert import upsert
from jobs.forecast import run


@pytest.fixture()
def engine_with_series(engine):
    """Series CPI_YOY synthetic: trend nhẹ + seasonality năm, 72 tháng từ 2020."""
    rows = []
    for i in range(72):
        year, month = 2020 + i // 12, i % 12 + 1
        value = 3.0 + 0.01 * i + 0.5 * math.sin(2 * math.pi * (i % 12) / 12)
        rows.append({
            "indicator_code": "CPI_YOY",
            "obs_date": date(year, month, 1),
            "value": round(value, 4),
            "source": "test",
        })
    upsert(engine, observations, rows)
    return engine


def test_forecast_e2e(engine_with_series):
    engine = engine_with_series
    exit_code = run(
        engine=engine,
        codes=["CPI_YOY"],
        horizon=6,
        horizons=[3, 6],
        holdout=8,
        step=4,
    )
    assert exit_code == 0

    with engine.connect() as conn:
        fc = conn.execute(select(forecasts)).all()
        bt = conn.execute(select(backtest_metrics)).all()

    # Dự phóng đủ 6 tháng tương lai, biên dưới <= yhat <= biên trên
    assert len(fc) == 6
    for row in fc:
        assert float(row.yhat_lower) <= float(row.yhat) <= float(row.yhat_upper)

    # Backtest ra metric cho cả 2 horizon, MAE hợp lý với series trơn
    assert {row.horizon_months for row in bt} == {3, 6}
    for row in bt:
        assert float(row.mae) < 2.0


def test_forecast_thieu_data_tra_ve_1(engine):
    # DB chỉ có vài điểm -> không chỉ số nào đủ data -> exit code 1
    assert run(engine=engine, codes=["CPI_YOY"]) == 1
