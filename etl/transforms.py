"""Biến đổi dữ liệu: tính CPI YoY từ chỉ số CPI gốc."""

import pandas as pd


def compute_yoy(series: pd.Series) -> pd.Series:
    """Tính % thay đổi so với cùng tháng năm trước (YoY).

    series: index là ngày (đầu tháng), value là chỉ số CPI gốc.
    Tháng nào thiếu kỳ gốc 12 tháng trước thì bỏ qua (không nội suy).
    """
    s = series.sort_index()
    by_month = {(d.year, d.month): float(v) for d, v in s.items()}

    out = {}
    for d, v in s.items():
        base = by_month.get((d.year - 1, d.month))
        if base:
            out[d] = (float(v) / base - 1.0) * 100.0
    return pd.Series(out, dtype=float)
