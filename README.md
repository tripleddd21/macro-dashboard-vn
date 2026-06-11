# 📊 Macro Dashboard VN

Dashboard theo dõi chỉ số vĩ mô "always fresh" kèm nhận định AI tiếng Việt (framework Dalio growth-inflation quadrant) và dự phóng Prophet 24 tháng kèm vùng bất định.

> ⚠️ **Dự phóng và nhận định chỉ mang tính tham khảo, không phải khuyến nghị đầu tư.**

## Chạy local (không cần account nào)

Yêu cầu: [uv](https://docs.astral.sh/uv/) (tự cài Python 3.12).

```bash
uv sync                                    # cài dependencies
uv run python -m db.seed                   # tạo schema SQLite + danh mục chỉ số
uv run python -m jobs.etl --mode intraday  # kéo DXY, vàng, USD/VND, VN-Index (không cần key)
uv run streamlit run app/streamlit_app.py  # mở dashboard
```

Có thêm FRED API key (free, 2 phút đăng ký) thì chạy được data macro Mỹ + forecast:

```bash
cp .env.example .env                       # điền FRED_API_KEY vào .env
uv run python -m jobs.etl --mode daily     # FEDFUNDS, CPI (+ YoY), DGS10 từ 2000
uv run python -m jobs.forecast             # Prophet 24 tháng + backtest MAE/MAPE
uv run python -m jobs.commentary           # cần thêm GEMINI_API_KEY (free)
```

Test: `uv run pytest`

## Kiến trúc

```
FRED · yfinance · vnstock
        │
        ▼
GitHub Actions cron (jobs/etl.py)
        │
        ▼
jobs/forecast.py ◄──► Database (SQLite local / Supabase prod) ◄──► jobs/commentary.py (Gemini API)
        │
        ▼
app/streamlit_app.py (CHỈ đọc DB)
```

- Web app không bao giờ gọi API nguồn hay gọi AI lúc user xem trang.
- Mọi job idempotent (upsert theo primary key) — chạy lại không tạo bản ghi trùng.
- Commentary cache theo `input_hash` — data không đổi thì không gọi AI (Gemini free tier, chi phí $0).

## Checklist deploy production (~30 phút)

1. **FRED API key** — đăng ký free tại [fred.stlouisfed.org](https://fred.stlouisfed.org/docs/api/api_key.html).
2. **GitHub repo** — tạo repo (khuyên để **public**: GitHub Actions không giới hạn phút chạy), push code:
   ```bash
   git remote add origin <repo-url>
   git push -u origin main
   ```
3. **Supabase** — tạo project free tier, lấy connection string dạng pooler
   (Settings → Database → Connection string, port 6543), rồi tạo schema:
   ```bash
   # PowerShell: $env:DATABASE_URL="postgresql://..."; uv run python -m db.seed
   DATABASE_URL="postgresql://..." uv run python -m db.seed
   ```
4. **Gemini API key** — lấy free tại [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (không cần thẻ).
5. **GitHub Actions Secrets** (repo → Settings → Secrets and variables → Actions):
   `DATABASE_URL`, `FRED_API_KEY`, `GEMINI_API_KEY`.
   Chạy thử từng workflow bằng nút **Run workflow** (workflow_dispatch) trước khi chờ cron.
6. **Streamlit Community Cloud** — [share.streamlit.io](https://share.streamlit.io) → New app →
   trỏ repo, main file `app/streamlit_app.py`, thêm secret:
   ```toml
   DATABASE_URL = "postgresql://..."
   ```

Nghiệm thu Phase 1: bảng `observations` tự cập nhật 3 ngày liên tục không cần can thiệp tay.

## Cấu trúc thư mục

| Thư mục | Vai trò |
|---|---|
| `db/` | Schema 5 bảng, kết nối engine, upsert helper, seed danh mục |
| `etl/` | Fetcher FRED / yfinance / vnstock + tính CPI YoY |
| `jobs/` | 3 job chạy theo cron: `etl.py`, `forecast.py`, `commentary.py` |
| `app/` | Web Streamlit (chỉ đọc DB) |
| `tests/` | pytest: upsert idempotent, YoY, forecast e2e, cache commentary |
| `.github/workflows/` | Cron: ETL 15 phút / ETL daily + commentary / forecast tuần |
