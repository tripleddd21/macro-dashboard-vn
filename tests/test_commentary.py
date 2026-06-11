"""Test logic cache input_hash: cùng data chỉ gọi AI đúng 1 lần."""

from datetime import date

from sqlalchemy import func, select

from db.schema import commentary, observations
from db.upsert import upsert
from jobs.commentary import run


class StubClient:
    """Giả lập Anthropic client — đếm số lần gọi, không tốn tiền."""

    def __init__(self):
        self.calls = 0
        self.messages = self

    def create(self, **kwargs):
        self.calls += 1

        class Msg:
            content = [type("Block", (), {
                "text": "QUADRANT: Tăng trưởng + Lạm phát giảm\n\n## Nhận định theo nhóm tài sản\n- **Vàng:** ổn định."
            })()]

        return Msg()


def test_cung_data_chi_goi_ai_mot_lan(engine):
    upsert(engine, observations, [
        {"indicator_code": "CPI_YOY", "obs_date": date(2026, 5, 1), "value": 2.8, "source": "test"},
    ])
    client = StubClient()

    assert run(engine=engine, client=client) == 0
    assert run(engine=engine, client=client) == 0  # data y nguyên -> skip

    assert client.calls == 1
    with engine.connect() as conn:
        n = conn.execute(select(func.count()).select_from(commentary)).scalar_one()
        row = conn.execute(select(commentary)).one()
    assert n == 1
    assert row.quadrant == "Tăng trưởng + Lạm phát giảm"
    assert "tham khảo" in row.content_md  # disclaimer luôn được kèm


def test_chua_co_data_tra_ve_1(engine):
    assert run(engine=engine, client=StubClient()) == 1
