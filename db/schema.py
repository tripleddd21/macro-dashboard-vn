"""Schema 5 bảng theo spec CLAUDE.md mục 5 (SQLAlchemy Core, chạy được cả SQLite lẫn Postgres)."""

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    func,
)

metadata = MetaData()

# Danh mục chỉ số
indicators = Table(
    "indicators",
    metadata,
    Column("code", Text, primary_key=True),          # 'FEDFUNDS', 'GOLD', ...
    Column("name_vi", Text, nullable=False),
    Column("source", Text, nullable=False),          # 'fred' | 'yfinance' | 'vnstock' | 'derived'
    Column("source_id", Text, nullable=False),       # series ID / ticker tại nguồn
    Column("frequency", Text, nullable=False),       # 'intraday' | 'daily' | 'monthly'
    Column("unit", Text),
)

# Dữ liệu time series
observations = Table(
    "observations",
    metadata,
    Column("indicator_code", Text, ForeignKey("indicators.code"), primary_key=True),
    Column("obs_date", Date, primary_key=True),
    Column("value", Numeric, nullable=False),
    Column("source", Text),                          # truy vết nguồn (spec mục 4)
    Column("fetched_at", DateTime(timezone=True), server_default=func.now()),
)

# Kết quả dự báo
forecasts = Table(
    "forecasts",
    metadata,
    Column("indicator_code", Text, ForeignKey("indicators.code"), primary_key=True),
    Column("model", Text, primary_key=True),         # 'prophet' | 'var'
    Column("run_at", DateTime(timezone=True), primary_key=True),
    Column("target_date", Date, primary_key=True),
    Column("yhat", Numeric, nullable=False),
    Column("yhat_lower", Numeric, nullable=False),   # biên dưới 80%
    Column("yhat_upper", Numeric, nullable=False),   # biên trên 80%
)

# Kết quả backtest (minh bạch sai số)
backtest_metrics = Table(
    "backtest_metrics",
    metadata,
    Column("indicator_code", Text, ForeignKey("indicators.code"), primary_key=True),
    Column("model", Text, primary_key=True),
    Column("horizon_months", Integer, primary_key=True),  # 3 / 6 / 12 / 24
    Column("mae", Numeric),
    Column("mape", Numeric),
    Column("evaluated_at", DateTime(timezone=True), server_default=func.now()),
)

# Nhận định AI (cache)
commentary = Table(
    "commentary",
    metadata,
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("quadrant", Text),                        # regime Dalio hiện tại
    Column("content_md", Text, nullable=False),      # nhận định tiếng Việt, markdown
    Column("model", Text, nullable=False),
    Column("input_hash", Text, nullable=False, unique=True),
)
