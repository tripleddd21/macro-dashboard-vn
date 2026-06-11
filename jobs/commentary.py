"""Job commentary: sinh nhận định AI tiếng Việt theo framework Dalio quadrant.

Chạy: python -m jobs.commentary

Dùng Gemini API free tier (aistudio.google.com) — chi phí $0.
Kiểm soát quota: tính input_hash từ snapshot data; nếu hash đã có trong
bảng commentary thì bỏ qua, KHÔNG gọi AI trùng.
"""

import hashlib
import json
import logging
import sys
import time

from sqlalchemy import Engine, select

from db import get_engine, init_db
from db.schema import commentary, forecasts, indicators, observations

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("jobs.commentary")

MODEL = "gemini-2.5-flash"
DISCLAIMER = "Dự phóng và nhận định chỉ mang tính tham khảo, không phải khuyến nghị đầu tư."

# System prompt cố định, đặt đầu request — cache-friendly theo spec
SYSTEM_PROMPT = f"""Bạn là chuyên gia phân tích vĩ mô cho nhà đầu tư cá nhân Việt Nam.
Bạn nhận snapshot JSON gồm giá trị mới nhất của các chỉ số vĩ mô (lãi suất Fed, lạm phát Mỹ YoY,
lợi suất 10Y Mỹ, DXY, giá vàng, tỷ giá USD/VND, VN-Index) kèm dự phóng 12 tháng.

Nhiệm vụ: viết nhận định tiếng Việt theo framework Ray Dalio growth-inflation quadrant.

Định dạng output BẮT BUỘC:
- Dòng đầu tiên: `QUADRANT: <tên quadrant>` — một trong: "Tăng trưởng + Lạm phát tăng",
  "Tăng trưởng + Lạm phát giảm", "Suy giảm + Lạm phát tăng", "Suy giảm + Lạm phát giảm".
- Sau đó là markdown gồm đúng các mục:

  ## Nhận định từng chỉ số
  Mỗi chỉ số một đoạn 2-4 câu: giá trị hiện tại, thay đổi so với kỳ trước, xu hướng theo
  dự phóng 12 tháng (nếu có trong snapshot), và ý nghĩa với nhà đầu tư Việt Nam:
  - **Lãi suất Fed:** ...
  - **Lạm phát Mỹ (YoY):** ...
  - **Lợi suất 10Y Mỹ:** ...
  - **Chỉ số USD (DXY):** ...
  - **Giá vàng thế giới:** ...
  - **Tỷ giá USD/VND:** ...
  - **VN-Index:** ...

  ## Regime hiện tại & dòng tiền
  Đoạn 4-6 câu: giải thích vì sao data hiện tại rơi vào quadrant đã chọn, và với regime này
  dòng tiền toàn cầu thường bị HÚT VÀO những loại tài sản nào / RÚT KHỎI những loại nào.
  Sau đó liệt kê xếp hạng:
  - **Hưởng lợi:** các nhóm tài sản hưởng lợi trong regime này (ví dụ: cổ phiếu, trái phiếu,
    vàng, hàng hóa, tiền mặt/tiền gửi, bất động sản) kèm 1 câu lý do mỗi nhóm.
  - **Bất lợi:** các nhóm chịu áp lực kèm lý do.
  Liên hệ ngắn với bối cảnh Việt Nam (tỷ giá, dòng vốn ngoại vào chứng khoán VN).

  ## Nhận định theo nhóm tài sản
  - **Vàng:** 1-2 câu
  - **Cổ phiếu:** 1-2 câu
  - **Tiền gửi:** 1-2 câu

  ## 3 điểm đáng chú ý tuần này
  1. ...
  2. ...
  3. ...

- Kết thúc bằng dòng in nghiêng: *{DISCLAIMER}*

Giọng văn: rõ ràng, dễ hiểu với người không chuyên, không thuật ngữ rườm rà.
Mô tả dòng tiền theo regime là quy luật lịch sử/khung phân tích, KHÔNG phải khuyến nghị mua/bán cụ thể."""

SNAPSHOT_CODES = ["FEDFUNDS", "CPI_YOY", "DGS10", "DXY", "GOLD", "USDVND", "VNINDEX"]


def build_snapshot(engine: Engine) -> dict:
    """Snapshot đầu vào: giá trị mới nhất + kỳ trước của từng chỉ số, kèm dự phóng 12 tháng."""
    snapshot: dict = {"indicators": {}, "forecast_12m": {}}

    with engine.connect() as conn:
        names = dict(conn.execute(select(indicators.c.code, indicators.c.name_vi)).all())
        for code in SNAPSHOT_CODES:
            rows = conn.execute(
                select(observations.c.obs_date, observations.c.value)
                .where(observations.c.indicator_code == code)
                .order_by(observations.c.obs_date.desc())
                .limit(2)
            ).all()
            if not rows:
                continue
            latest = rows[0]
            prev = rows[1] if len(rows) > 1 else None
            snapshot["indicators"][code] = {
                "name": names.get(code, code),
                "date": str(latest.obs_date),
                "value": float(latest.value),
                "prev_value": float(prev.value) if prev else None,
            }

        # Dự phóng ~12 tháng tới từ lần chạy forecast mới nhất
        for code in ("FEDFUNDS", "CPI_YOY", "DGS10"):
            rows = conn.execute(
                select(forecasts.c.target_date, forecasts.c.yhat, forecasts.c.run_at)
                .where(forecasts.c.indicator_code == code)
                .order_by(forecasts.c.run_at.desc(), forecasts.c.target_date)
            ).all()
            if rows:
                latest_run = rows[0].run_at
                run_rows = [r for r in rows if r.run_at == latest_run]
                mid = run_rows[min(11, len(run_rows) - 1)]
                snapshot["forecast_12m"][code] = {
                    "target_date": str(mid.target_date),
                    "yhat": float(mid.yhat),
                }
    return snapshot


def input_hash(snapshot: dict) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def hash_exists(engine: Engine, h: str) -> bool:
    with engine.connect() as conn:
        return conn.execute(
            select(commentary.c.id).where(commentary.c.input_hash == h)
        ).first() is not None


def call_ai(snapshot: dict, client=None) -> str:
    """Gọi Gemini API. client truyền vào được để test với stub."""
    if client is None:
        from google import genai

        client = genai.Client()  # đọc GEMINI_API_KEY từ env
    from google.genai import types

    response = client.models.generate_content(
        model=MODEL,
        contents="Snapshot dữ liệu vĩ mô hiện tại:\n```json\n"
                 + json.dumps(snapshot, ensure_ascii=False, indent=2, default=str)
                 + "\n```",
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,  # cố định, tách khỏi data snapshot
            max_output_tokens=4096,  # nhận định dài: từng chỉ số + dòng tiền theo regime
            # Tắt thinking: token suy nghĩ ăn vào max_output_tokens làm cụt output,
            # và task viết theo format cố định không cần suy luận sâu
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    candidates = getattr(response, "candidates", None)
    if candidates and "MAX_TOKENS" in str(candidates[0].finish_reason):
        log.warning("Output AI bị cắt do chạm max_output_tokens — cân nhắc tăng giới hạn")
    return response.text


def parse_response(text: str) -> tuple[str | None, str]:
    """Tách dòng QUADRANT khỏi phần nội dung markdown."""
    quadrant = None
    lines = text.strip().splitlines()
    if lines and lines[0].upper().startswith("QUADRANT:"):
        quadrant = lines[0].split(":", 1)[1].strip()
        lines = lines[1:]
    content = "\n".join(lines).strip()
    if DISCLAIMER not in content:
        content += f"\n\n*{DISCLAIMER}*"
    return quadrant, content


def run(engine: Engine | None = None, client=None) -> int:
    engine = engine or get_engine()
    init_db(engine)

    snapshot = build_snapshot(engine)
    if not snapshot["indicators"]:
        log.error("Chưa có data trong observations — chạy ETL trước")
        return 1

    h = input_hash(snapshot)
    if hash_exists(engine, h):
        log.info("input_hash %s đã có — bỏ qua, không gọi AI", h[:12])
        return 0

    # Retry lỗi tạm thời (503 quá tải, mạng). Nếu vẫn fail thì bỏ qua lượt này —
    # hash chưa được lưu nên lần cron sau sẽ tự sinh lại; dashboard vẫn chạy với
    # nhận định cũ, không cần đánh fail cả workflow.
    text = None
    for attempt in range(1, 4):
        try:
            text = call_ai(snapshot, client=client)
            break
        except Exception:
            log.exception("Gọi AI thất bại (lần %d/3)", attempt)
            if attempt < 3:
                time.sleep(20 * attempt)
    if text is None:
        log.error("Bỏ qua commentary lượt này — sẽ thử lại ở lần chạy sau")
        return 0
    quadrant, content = parse_response(text)
    with engine.begin() as conn:
        conn.execute(commentary.insert().values(
            quadrant=quadrant,
            content_md=content,
            model=MODEL,
            input_hash=h,
        ))
    log.info("Đã lưu nhận định mới (quadrant=%s, hash=%s)", quadrant, h[:12])
    return 0


if __name__ == "__main__":
    sys.exit(run())
