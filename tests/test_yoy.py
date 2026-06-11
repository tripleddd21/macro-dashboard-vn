"""Test tính YoY từ CPI: đúng số, xử lý thiếu tháng, không đủ 12 tháng."""

import pandas as pd
import pytest

from etl.transforms import compute_yoy


def _monthly_index(start: str, n: int) -> pd.DatetimeIndex:
    return pd.date_range(start=start, periods=n, freq="MS")


def test_yoy_dung_so():
    # CPI tăng đều: tháng 1/2025 = 100, tháng 1/2026 = 103 -> YoY = 3%
    idx = _monthly_index("2025-01-01", 13)
    values = [100 + i * 0.25 for i in range(13)]  # 100.0 ... 103.0
    yoy = compute_yoy(pd.Series(values, index=idx))

    assert len(yoy) == 1  # chỉ tháng 1/2026 có kỳ gốc 12 tháng trước
    assert yoy.iloc[0] == pytest.approx(3.0)


def test_yoy_thieu_thang_giua():
    # Thiếu tháng 6/2025 -> tháng 6/2026 không tính được, các tháng khác vẫn tính
    idx = _monthly_index("2025-01-01", 18)
    s = pd.Series([100.0 + i for i in range(18)], index=idx)
    s = s.drop(pd.Timestamp("2025-06-01"))
    yoy = compute_yoy(s)

    assert pd.Timestamp("2026-06-01") not in yoy.index
    assert pd.Timestamp("2026-01-01") in yoy.index
    assert yoy[pd.Timestamp("2026-01-01")] == pytest.approx(12.0)  # 112/100 - 1


def test_yoy_chua_du_12_thang_tra_ve_rong():
    idx = _monthly_index("2026-01-01", 6)
    yoy = compute_yoy(pd.Series([100.0] * 6, index=idx))
    assert yoy.empty
