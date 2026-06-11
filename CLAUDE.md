# Macro Dashboard VN — Project Spec

Dashboard theo dõi chỉ số vĩ mô "always fresh" kèm nhận định AI tiếng Việt và dự phóng ML 1-2 năm, hướng tới micro-SaaS cho nhà đầu tư cá nhân Việt Nam.

## 1. Mục tiêu & định vị

- Hiển thị các chỉ số vĩ mô then chốt, luôn cập nhật ngay khi nguồn công bố (không phải tick-by-tick realtime).
- Giá trị cốt lõi để bán: phần **diễn giải tiếng Việt tự động** theo framework Dalio growth-inflation quadrant, không phải số liệu thô.
- Module dự báo định vị là **"dự phóng kịch bản kèm vùng bất định"** (fan chart), KHÔNG phải máy tiên tri, KHÔNG phải khuyến nghị đầu tư.
- Chi phí vận hành mục tiêu: ~$0 — hạ tầng free tier + AI commentary dùng Gemini API free tier.

## 2. Tech stack

| Thành phần | Lựa chọn | Ghi chú |
|---|---|---|
| Ngôn ngữ | Python 3.11+ | |
| Scheduler/ETL | GitHub Actions cron | Free, không cần server |
| Database | Supabase (Postgres) free tier | Fallback dev local: SQLite |
| Forecast | Prophet (baseline), statsmodels VAR (phase 2) | |
| AI commentary | Gemini API (gemini-2.5-flash, free tier) | Kết quả cache vào DB |
| Web app MVP | Streamlit (Streamlit Community Cloud) | Migrate Next.js khi có khách trả tiền |
| Charting | Plotly (fan chart, line chart) | |

## 3. Kiến trúc

```
Nguồn data gốc (FRED · yfinance · vnstock)
        │
        ▼
Scheduler + ETL (GitHub Actions cron)
        │
        ▼
Forecast job ◄──► Database (Supabase) ◄──► Gemini API (nhận định)
(Prophet/VAR)           │
                        ▼
                Web app (Streamlit → Next.js)
```

Nguyên tắc: web app CHỈ đọc từ DB, không bao giờ gọi trực tiếp API nguồn. Forecast và commentary chạy theo job, kết quả lưu DB — không tính toán/gọi AI lúc user xem trang.

## 4. Nguồn data & chỉ số MVP

| Chỉ số | Nguồn | Series/Ticker | Tần suất kéo |
|---|---|---|---|
| Fed Funds Rate | FRED | `FEDFUNDS` | Hàng ngày (check mới) |
| CPI Mỹ (YoY) | FRED | `CPIAUCSL` (tự tính YoY) | Hàng ngày (check mới) |
| Lợi suất 10Y Mỹ | FRED | `DGS10` | Hàng ngày |
| DXY | yfinance | `DX-Y.NYB` | Mỗi 15 phút (giờ giao dịch) |
| Giá vàng | yfinance | `GC=F` | Mỗi 15 phút |
| Tỷ giá USD/VND | yfinance | `VND=X` (đối chiếu thêm nguồn VN nếu lệch) | Mỗi 15 phút |
| VN-Index | vnstock | `VNINDEX` | Mỗi 15 phút (giờ giao dịch VN) |

Quy tắc: FRED là source of truth cho data Mỹ. Mỗi bản ghi lưu kèm `source` và `fetched_at` để truy vết. KHÔNG hardcode API key — dùng biến môi trường.

## 5. Schema database

```sql
-- Danh mục chỉ số
CREATE TABLE indicators (
    code        TEXT PRIMARY KEY,        -- 'FEDFUNDS', 'GOLD', ...
    name_vi     TEXT NOT NULL,
    source      TEXT NOT NULL,           -- 'fred' | 'yfinance' | 'vnstock'
    source_id   TEXT NOT NULL,           -- series ID / ticker tại nguồn
    frequency   TEXT NOT NULL,           -- 'intraday' | 'daily' | 'monthly'
    unit        TEXT
);

-- Dữ liệu time series
CREATE TABLE observations (
    indicator_code TEXT REFERENCES indicators(code),
    obs_date       DATE NOT NULL,
    value          NUMERIC NOT NULL,
    fetched_at     TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (indicator_code, obs_date)
);

-- Kết quả dự báo
CREATE TABLE forecasts (
    indicator_code TEXT REFERENCES indicators(code),
    model          TEXT NOT NULL,        -- 'prophet' | 'var'
    run_at         TIMESTAMPTZ DEFAULT now(),
    target_date    DATE NOT NULL,
    yhat           NUMERIC NOT NULL,
    yhat_lower     NUMERIC NOT NULL,     -- biên dưới 80%
    yhat_upper     NUMERIC NOT NULL,     -- biên trên 80%
    PRIMARY KEY (indicator_code, model, run_at, target_date)
);

-- Kết quả backtest (minh bạch sai số)
CREATE TABLE backtest_metrics (
    indicator_code TEXT REFERENCES indicators(code),
    model          TEXT NOT NULL,
    horizon_months INT NOT NULL,         -- 3 / 6 / 12 / 24
    mae            NUMERIC,
    mape           NUMERIC,
    evaluated_at   TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (indicator_code, model, horizon_months)
);

-- Nhận định AI (cache)
CREATE TABLE commentary (
    id          BIGSERIAL PRIMARY KEY,
    created_at  TIMESTAMPTZ DEFAULT now(),
    quadrant    TEXT,                    -- regime Dalio hiện tại
    content_md  TEXT NOT NULL,           -- nhận định tiếng Việt, markdown
    model       TEXT NOT NULL,
    input_hash  TEXT NOT NULL UNIQUE     -- hash data đầu vào, tránh gọi AI trùng
);
```

## 6. Các job

### 6.1 ETL (`jobs/etl.py`)
- Cron 15 phút (giờ giao dịch): kéo giá thị trường từ yfinance/vnstock, upsert vào `observations`.
- Cron hàng ngày: check FRED có observation mới cho các series macro, upsert nếu có.
- Idempotent: chạy lại không tạo bản ghi trùng (upsert theo primary key).
- Log số bản ghi mới mỗi lần chạy.

### 6.2 Forecast (`jobs/forecast.py`)
- Trigger: sau khi ETL phát hiện data tháng mới (CPI, Fed Funds) hoặc chạy định kỳ hàng tuần.
- Baseline: Prophet đơn biến cho từng chỉ số macro, `interval_width=0.8`, horizon 24 tháng, ghi vào `forecasts`.
- Backtest bắt buộc: rolling-origin (ví dụ giữ lại 24 tháng cuối, dự báo từng bước), tính MAE/MAPE theo horizon 3/6/12/24 tháng, ghi vào `backtest_metrics`.
- Phase 2: thêm VAR đa biến (statsmodels) cho nhóm chỉ số liên quan (Fed Funds, CPI, DGS10).
- KHÔNG dùng deep learning cho data tần suất tháng (quá ít điểm dữ liệu).

### 6.3 Commentary (`jobs/commentary.py`)
- Trigger: sau ETL/forecast có data mới đáng kể.
- Tính `input_hash` từ snapshot data đầu vào; nếu hash đã có trong `commentary` thì bỏ qua (không gọi AI trùng).
- Gọi Gemini API: system prompt cố định (system_instruction), data snapshot đặt trong contents. Yêu cầu output: regime quadrant hiện tại + nhận định chi tiết từng chỉ số (2-4 câu/chỉ số) + phân tích dòng tiền theo regime (nhóm tài sản hưởng lợi/bất lợi, liên hệ Việt Nam) + nhận định ngắn theo nhóm tài sản (vàng, cổ phiếu, tiền gửi) + 3 điểm đáng chú ý tuần này.
- Luôn kèm câu disclaimer trong output.

## 7. Web app (Streamlit, `app/`)

Trang duy nhất cho MVP, thứ tự từ trên xuống:
1. Header + thời điểm cập nhật gần nhất.
2. Hàng card chỉ số: giá trị mới nhất + thay đổi so với kỳ trước.
3. Box nhận định AI mới nhất (đọc từ `commentary`).
4. Chart từng chỉ số: lịch sử + fan chart dự báo (vùng `yhat_lower`–`yhat_upper` tô mờ).
5. Bảng "Độ chính xác lịch sử của model" (đọc từ `backtest_metrics`) — minh bạch sai số là điểm bán hàng.
6. Footer disclaimer.

## 8. Lộ trình triển khai

### Phase 1 — Data nền (tuần 1)
- [ ] Setup repo, Supabase, schema, biến môi trường.
- [ ] ETL FRED + yfinance + vnstock chạy được local.
- [ ] GitHub Actions cron chạy ETL tự động.
- Nghiệm thu: `observations` tự cập nhật không cần can thiệp tay trong 3 ngày liên tục.

### Phase 2 — Web MVP (tuần 2)
- [ ] Streamlit đọc DB, card + chart lịch sử cho 7 chỉ số.
- [ ] Deploy Streamlit Community Cloud.
- Nghiệm thu: link public, load < 3s.

### Phase 3 — Forecast (tuần 3)
- [ ] Prophet + fan chart trên web.
- [ ] Backtest + bảng sai số trên web.
- Nghiệm thu: mỗi chỉ số macro có dự phóng 24 tháng kèm vùng tin cậy và MAE/MAPE hiển thị công khai.

### Phase 4 — AI commentary (tuần 4)
- [ ] Job commentary + hiển thị trên web.
- [ ] Kiểm tra chi phí: nhận định chỉ sinh khi có data mới (check `input_hash`).
- Nghiệm thu: nhận định tự cập nhật, nằm trong quota free tier Gemini (chi phí $0).

## 9. Biến môi trường

```
FRED_API_KEY=        # đăng ký free tại fred.stlouisfed.org
DATABASE_URL=        # bỏ trống = SQLite local; production = Postgres URI Supabase (pooler, port 6543)
GEMINI_API_KEY=      # lấy free tại aistudio.google.com/apikey
```

Ghi chú: dùng một biến `DATABASE_URL` duy nhất (thay cho `SUPABASE_URL`/`SUPABASE_KEY`) để cùng một code SQLAlchemy chạy được cả SQLite local lẫn Supabase Postgres.

Lưu trong GitHub Actions Secrets và `.env` local (gitignore).

## 10. Ràng buộc & nguyên tắc cho Claude Code

- Ưu tiên code đơn giản, dễ đọc (chủ repo đang học ML) — baseline trước, tối ưu sau.
- Mọi job phải idempotent và có log.
- Web không gọi API nguồn trực tiếp; AI không được gọi mỗi page load.
- Mọi nơi hiển thị dự báo/nhận định phải kèm disclaimer: "Dự phóng và nhận định chỉ mang tính tham khảo, không phải khuyến nghị đầu tư."
- Viết test tối thiểu cho: upsert ETL, tính YoY từ CPI, và pipeline forecast chạy end-to-end với data mẫu.