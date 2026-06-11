import pytest
from sqlalchemy import create_engine

from db import init_db
from db.schema import indicators
from db.upsert import upsert


@pytest.fixture()
def engine():
    """SQLite in-memory với đầy đủ schema + 1 indicator mẫu."""
    eng = create_engine("sqlite:///:memory:")
    init_db(eng)
    upsert(
        eng,
        indicators,
        [
            {"code": "CPI_RAW", "name_vi": "CPI Mỹ (chỉ số gốc)", "source": "fred",
             "source_id": "CPIAUCSL", "frequency": "monthly", "unit": "index"},
            {"code": "CPI_YOY", "name_vi": "Lạm phát Mỹ (YoY)", "source": "derived",
             "source_id": "CPIAUCSL", "frequency": "monthly", "unit": "%"},
        ],
    )
    return eng
