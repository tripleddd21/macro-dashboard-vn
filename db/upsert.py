"""Helper upsert dùng chung cho mọi job: INSERT ... ON CONFLICT DO UPDATE.

Hoạt động trên cả SQLite (dev local) và Postgres (Supabase) nhờ dialect insert
tương ứng của SQLAlchemy.
"""

from sqlalchemy import Engine, Table
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert


def upsert(engine: Engine, table: Table, rows: list[dict]) -> int:
    """Upsert rows theo primary key của bảng. Trả về số dòng gửi đi.

    Idempotent: chạy lại với cùng data không tạo bản ghi trùng,
    chỉ update các cột ngoài khóa chính.
    """
    if not rows:
        return 0

    insert_fn = pg_insert if engine.dialect.name == "postgresql" else sqlite_insert
    stmt = insert_fn(table).values(rows)

    key_cols = [c.name for c in table.primary_key.columns]
    update_cols = {
        c.name: stmt.excluded[c.name]
        for c in table.columns
        if c.name not in key_cols
    }
    if update_cols:
        stmt = stmt.on_conflict_do_update(index_elements=key_cols, set_=update_cols)
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=key_cols)

    with engine.begin() as conn:
        conn.execute(stmt)
    return len(rows)


def count_rows(engine: Engine, table: Table) -> int:
    """Đếm số dòng hiện có — dùng để log số bản ghi mới sau mỗi lần ETL."""
    from sqlalchemy import func, select

    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()
