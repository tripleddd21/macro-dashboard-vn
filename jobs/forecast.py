"""Job forecast: Prophet đơn biến + backtest rolling-origin.

Chạy: python -m jobs.forecast

- Dự phóng 24 tháng, vùng tin cậy 80% (interval_width=0.8) -> bảng forecasts.
- Backtest: giữ lại 24 tháng cuối, refit từng origin (bước 3 tháng),
  tính MAE/MAPE theo horizon 3/6/12/24 tháng -> bảng backtest_metrics.
"""

import logging
import sys
from datetime import datetime, timezone

import pandas as pd
from prophet import Prophet
from sqlalchemy import Engine, select

from db import get_engine, init_db
from db.schema import backtest_metrics, forecasts, observations
from db.upsert import upsert

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
logging.getLogger("prophet").setLevel(logging.WARNING)
log = logging.getLogger("jobs.forecast")

# Chỉ forecast series macro tần suất thấp — KHÔNG forecast giá thị trường intraday
FORECAST_CODES = ["FEDFUNDS", "CPI_YOY", "DGS10"]
HORIZON_MONTHS = 24
BACKTEST_HOLDOUT = 24      # số tháng cuối giữ lại làm backtest
BACKTEST_STEP = 3          # bước nhảy giữa các origin (refit mỗi 3 tháng)
BACKTEST_HORIZONS = [3, 6, 12, 24]
MIN_TRAIN_POINTS = 36      # tối thiểu 3 năm data mới đáng tin để fit


def load_monthly_series(engine: Engine, code: str) -> pd.Series:
    """Đọc series từ DB, resample về tháng (lấy giá trị cuối tháng, mốc đầu tháng)."""
    with engine.connect() as conn:
        result = conn.execute(
            select(observations.c.obs_date, observations.c.value)
            .where(observations.c.indicator_code == code)
            .order_by(observations.c.obs_date)
        ).all()
    if not result:
        return pd.Series(dtype=float)
    s = pd.Series(
        [float(v) for _, v in result],
        index=pd.to_datetime([str(d) for d, _ in result]),
    )
    return s.resample("MS").last().dropna()


def fit_predict(series: pd.Series, periods: int) -> pd.DataFrame:
    """Fit Prophet và trả về DataFrame dự phóng tương lai (ds, yhat, yhat_lower, yhat_upper)."""
    train = pd.DataFrame({"ds": series.index, "y": series.values})
    model = Prophet(
        interval_width=0.8,
        weekly_seasonality=False,   # data tháng — không có seasonality tuần/ngày
        daily_seasonality=False,
    )
    model.fit(train)
    future = model.make_future_dataframe(periods=periods, freq="MS", include_history=False)
    pred = model.predict(future)
    return pred[["ds", "yhat", "yhat_lower", "yhat_upper"]]


def backtest(
    series: pd.Series,
    horizons: list[int] = BACKTEST_HORIZONS,
    holdout: int = BACKTEST_HOLDOUT,
    step: int = BACKTEST_STEP,
) -> dict[int, dict[str, float]]:
    """Rolling-origin backtest: refit tại từng origin, so dự báo với thực tế.

    Trả về {horizon: {"mae": ..., "mape": ...}} cho các horizon có đủ dữ liệu.
    """
    errors: dict[int, list[float]] = {h: [] for h in horizons}
    pct_errors: dict[int, list[float]] = {h: [] for h in horizons}
    max_h = max(horizons)

    for origin in range(len(series) - holdout, len(series), step):
        train = series.iloc[:origin]
        if len(train) < MIN_TRAIN_POINTS:
            continue
        pred = fit_predict(train, periods=max_h)
        for h in horizons:
            actual_idx = origin + h - 1
            if actual_idx >= len(series):
                continue
            actual = float(series.iloc[actual_idx])
            yhat = float(pred["yhat"].iloc[h - 1])
            errors[h].append(abs(yhat - actual))
            if abs(actual) > 1e-9:
                pct_errors[h].append(abs(yhat - actual) / abs(actual) * 100.0)

    metrics = {}
    for h in horizons:
        if errors[h]:
            metrics[h] = {
                "mae": sum(errors[h]) / len(errors[h]),
                "mape": (sum(pct_errors[h]) / len(pct_errors[h])) if pct_errors[h] else None,
            }
    return metrics


def run(
    engine: Engine | None = None,
    codes: list[str] = FORECAST_CODES,
    horizon: int = HORIZON_MONTHS,
    horizons: list[int] = BACKTEST_HORIZONS,
    holdout: int = BACKTEST_HOLDOUT,
    step: int = BACKTEST_STEP,
) -> int:
    engine = engine or get_engine()
    init_db(engine)
    run_at = datetime.now(timezone.utc)
    n_done = 0

    for code in codes:
        series = load_monthly_series(engine, code)
        if len(series) < MIN_TRAIN_POINTS:
            log.warning("%s: chỉ có %d tháng data (< %d) — bỏ qua", code, len(series), MIN_TRAIN_POINTS)
            continue

        # 1) Dự phóng chính thức
        pred = fit_predict(series, periods=horizon)
        rows = [
            {
                "indicator_code": code,
                "model": "prophet",
                "run_at": run_at,
                "target_date": r.ds.date(),
                "yhat": round(float(r.yhat), 4),
                "yhat_lower": round(float(r.yhat_lower), 4),
                "yhat_upper": round(float(r.yhat_upper), 4),
            }
            for r in pred.itertuples()
        ]
        upsert(engine, forecasts, rows)
        log.info("%s: dự phóng %d tháng (đến %s)", code, len(rows), rows[-1]["target_date"])

        # 2) Backtest minh bạch sai số
        metrics = backtest(series, horizons=horizons, holdout=holdout, step=step)
        metric_rows = [
            {
                "indicator_code": code,
                "model": "prophet",
                "horizon_months": h,
                "mae": round(m["mae"], 4),
                "mape": round(m["mape"], 4) if m["mape"] is not None else None,
                "evaluated_at": run_at,
            }
            for h, m in metrics.items()
        ]
        upsert(engine, backtest_metrics, metric_rows)
        log.info("%s: backtest %s", code,
                 {h: f"MAE={m['mae']:.3f}" for h, m in metrics.items()})
        n_done += 1

    if n_done == 0:
        log.error("Không có chỉ số nào đủ data để forecast")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
