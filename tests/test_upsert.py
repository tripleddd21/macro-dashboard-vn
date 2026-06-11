"""Test upsert idempotent: chạy 2 lần không tạo bản ghi trùng, giá trị được update."""

from datetime import date

from sqlalchemy import select

from db.schema import observations
from db.upsert import count_rows, upsert


ROWS = [
    {"indicator_code": "CPI_RAW", "obs_date": date(2026, 1, 1), "value": 320.5, "source": "fred"},
    {"indicator_code": "CPI_RAW", "obs_date": date(2026, 2, 1), "value": 321.1, "source": "fred"},
]


def test_upsert_chay_lai_khong_trung(engine):
    upsert(engine, observations, ROWS)
    upsert(engine, observations, ROWS)  # chạy lại y nguyên
    assert count_rows(engine, observations) == 2


def test_upsert_update_gia_tri_moi(engine):
    upsert(engine, observations, ROWS)
    # Nguồn sửa lại số liệu tháng 2 (data revision) — upsert phải update, không thêm dòng
    revised = [{"indicator_code": "CPI_RAW", "obs_date": date(2026, 2, 1), "value": 999.9, "source": "fred"}]
    upsert(engine, observations, revised)

    assert count_rows(engine, observations) == 2
    with engine.connect() as conn:
        value = conn.execute(
            select(observations.c.value).where(observations.c.obs_date == date(2026, 2, 1))
        ).scalar_one()
    assert float(value) == 999.9


def test_upsert_rong_tra_ve_0(engine):
    assert upsert(engine, observations, []) == 0
