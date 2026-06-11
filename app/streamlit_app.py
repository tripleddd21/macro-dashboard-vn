"""Macro Dashboard VN — web MVP (Streamlit).

Nguyên tắc: CHỈ đọc từ DB, không gọi API nguồn, không gọi AI lúc xem trang.
Chạy local: uv run streamlit run app/streamlit_app.py
"""

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# Cho phép import db/ khi Streamlit chạy từ thư mục gốc hoặc Streamlit Cloud
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db import get_engine  # noqa: E402

DISCLAIMER = "Dự phóng và nhận định chỉ mang tính tham khảo, không phải khuyến nghị đầu tư."

# Thứ tự hiển thị (CPI_RAW chỉ là số liệu trung gian, không hiển thị)
DISPLAY_CODES = ["FEDFUNDS", "CPI_YOY", "DGS10", "DXY", "GOLD", "USDVND", "VNINDEX"]

st.set_page_config(page_title="Macro Dashboard VN", page_icon="📊", layout="wide")


@st.cache_resource
def engine():
    return get_engine()


@st.cache_data(ttl=300)
def load_indicators() -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM indicators", engine())


@st.cache_data(ttl=300)
def load_observations() -> pd.DataFrame:
    df = pd.read_sql(
        "SELECT indicator_code, obs_date, value, fetched_at FROM observations", engine()
    )
    df["obs_date"] = pd.to_datetime(df["obs_date"])
    df["value"] = df["value"].astype(float)
    return df.sort_values("obs_date")


@st.cache_data(ttl=300)
def load_latest_forecasts() -> pd.DataFrame:
    """Lấy lần chạy forecast mới nhất của mỗi (indicator, model)."""
    df = pd.read_sql("SELECT * FROM forecasts", engine())
    if df.empty:
        return df
    df["target_date"] = pd.to_datetime(df["target_date"])
    latest_runs = df.groupby(["indicator_code", "model"])["run_at"].transform("max")
    df = df[df["run_at"] == latest_runs]
    for col in ("yhat", "yhat_lower", "yhat_upper"):
        df[col] = df[col].astype(float)
    return df.sort_values("target_date")


@st.cache_data(ttl=300)
def load_backtest_metrics() -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM backtest_metrics", engine())


@st.cache_data(ttl=300)
def load_latest_commentary() -> dict | None:
    df = pd.read_sql("SELECT * FROM commentary ORDER BY created_at DESC LIMIT 1", engine())
    return None if df.empty else df.iloc[0].to_dict()


def fmt_value(code: str, value: float) -> str:
    if code in ("FEDFUNDS", "CPI_YOY", "DGS10"):
        return f"{value:,.2f}%"
    if code == "USDVND":
        return f"{value:,.0f}"
    return f"{value:,.1f}"


def fan_chart(code: str, name_vi: str, hist: pd.DataFrame, fc: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=hist["obs_date"], y=hist["value"],
        mode="lines", name="Lịch sử", line=dict(color="#1f77b4", width=2),
    ))
    if not fc.empty:
        fig.add_trace(go.Scatter(
            x=fc["target_date"], y=fc["yhat_upper"],
            mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip",
        ))
        fig.add_trace(go.Scatter(
            x=fc["target_date"], y=fc["yhat_lower"],
            mode="lines", line=dict(width=0), fill="tonexty",
            fillcolor="rgba(255,127,14,0.2)", name="Vùng tin cậy 80%",
        ))
        fig.add_trace(go.Scatter(
            x=fc["target_date"], y=fc["yhat"],
            mode="lines", name="Dự phóng", line=dict(color="#ff7f0e", dash="dash"),
        ))
    fig.update_layout(
        title=name_vi, height=350, margin=dict(l=40, r=20, t=50, b=30),
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    return fig


def main() -> None:
    obs = load_observations()
    inds = load_indicators().set_index("code")

    # ── 1. Header + thời điểm cập nhật ──────────────────────────────────
    st.title("📊 Macro Dashboard VN")
    if obs.empty:
        st.warning("Chưa có dữ liệu. Chạy `python -m jobs.etl --mode intraday` trước.")
        st.stop()
    last_fetch = pd.to_datetime(obs["fetched_at"]).max()
    st.caption(f"Cập nhật gần nhất: {last_fetch:%d/%m/%Y %H:%M} (UTC)")

    # ── 2. Hàng card chỉ số ─────────────────────────────────────────────
    cols = st.columns(len(DISPLAY_CODES))
    for col, code in zip(cols, DISPLAY_CODES):
        series = obs[obs["indicator_code"] == code]
        if series.empty:
            col.metric(inds.loc[code, "name_vi"] if code in inds.index else code, "—")
            continue
        latest = series.iloc[-1]["value"]
        prev = series.iloc[-2]["value"] if len(series) >= 2 else None
        delta = f"{latest - prev:+,.2f}" if prev is not None else None
        col.metric(inds.loc[code, "name_vi"], fmt_value(code, latest), delta)

    # ── 3. Box nhận định AI mới nhất ────────────────────────────────────
    st.divider()
    st.subheader("🤖 Nhận định AI")
    comment = load_latest_commentary()
    if comment:
        quadrant = comment.get("quadrant")
        if quadrant:
            st.markdown(f"**Regime hiện tại (Dalio quadrant):** `{quadrant}`")
        st.markdown(comment["content_md"])
        st.caption(f"Sinh bởi {comment['model']} lúc {pd.to_datetime(comment['created_at']):%d/%m/%Y %H:%M}")
    else:
        st.info("Chưa có nhận định. Chạy `python -m jobs.commentary` sau khi có data.")
    st.caption(f"⚠️ {DISCLAIMER}")

    # ── 4. Chart từng chỉ số: lịch sử + fan chart dự báo ────────────────
    st.divider()
    st.subheader("📈 Diễn biến & dự phóng")
    forecasts = load_latest_forecasts()
    chart_cols = st.columns(2)
    for i, code in enumerate(DISPLAY_CODES):
        hist = obs[obs["indicator_code"] == code]
        if hist.empty:
            continue
        fc = forecasts[forecasts["indicator_code"] == code] if not forecasts.empty else pd.DataFrame()
        name_vi = inds.loc[code, "name_vi"] if code in inds.index else code
        chart_cols[i % 2].plotly_chart(
            fan_chart(code, name_vi, hist, fc), use_container_width=True
        )
    st.caption(f"⚠️ {DISCLAIMER}")

    # ── 5. Bảng độ chính xác lịch sử của model ──────────────────────────
    st.divider()
    st.subheader("🎯 Độ chính xác lịch sử của model")
    st.caption("Sai số backtest rolling-origin trên 24 tháng gần nhất — minh bạch để bạn tự đánh giá độ tin cậy.")
    metrics = load_backtest_metrics()
    if metrics.empty:
        st.info("Chưa có kết quả backtest. Chạy `python -m jobs.forecast` để tạo.")
    else:
        metrics = metrics.merge(
            inds["name_vi"], left_on="indicator_code", right_index=True, how="left"
        )
        show = metrics[["name_vi", "model", "horizon_months", "mae", "mape"]].rename(columns={
            "name_vi": "Chỉ số", "model": "Model",
            "horizon_months": "Horizon (tháng)", "mae": "MAE", "mape": "MAPE (%)",
        })
        st.dataframe(show, use_container_width=True, hide_index=True)

    # ── 6. Footer disclaimer ────────────────────────────────────────────
    st.divider()
    st.caption(
        f"**{DISCLAIMER}** Dữ liệu từ FRED, Yahoo Finance, vnstock — có thể trễ so với nguồn. "
        "Dashboard phục vụ mục đích thông tin và giáo dục."
    )


main()
