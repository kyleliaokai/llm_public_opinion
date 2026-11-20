from sqlalchemy import (Boolean, Column, Float, Index, Integer, MetaData, PrimaryKeyConstraint, String, Table,
                        Text)

metadata = MetaData()

pathogen = Table(
    "pathogen", metadata,
    Column("code", String, primary_key=True),
    Column("name_zh", String, nullable=False),
    Column("name_en", String),
    Column("category", String, nullable=False),
    Column("color", String),
    Column("sort", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
)
pathogen_alias = Table(
    "pathogen_alias", metadata,
    Column("alias_folded", String, primary_key=True),
    Column("alias_raw", String, nullable=False),
    Column("pathogen_code", String, nullable=False),
)
country = Table(
    "country", metadata,
    Column("iso3", String, primary_key=True),
    Column("name_zh", String, nullable=False),
    Column("name_en", String),
    Column("continent", String),
    Column("lon", Float),
    Column("lat", Float),
    Column("pop_est", Integer),
    Column("income_grp", String),
)
country_alias = Table(
    "country_alias", metadata,
    Column("alias_folded", String, primary_key=True),
    Column("iso3", String, nullable=False),
    Column("province_code", String),
)
province = Table(
    "province", metadata,
    Column("code", String, primary_key=True),
    Column("name_zh", String, nullable=False),
    Column("short_name", String, nullable=False),
    Column("lon", Float),
    Column("lat", Float),
)
province_alias = Table(
    "province_alias", metadata,
    Column("alias_folded", String, primary_key=True),
    Column("province_code", String, nullable=False),
)
alias_pending = Table(
    "alias_pending", metadata,
    Column("kind", String, nullable=False),
    Column("alias_folded", String, nullable=False),
    Column("alias_raw", String, nullable=False),
    Column("scope", String),
    Column("count", Integer, nullable=False, default=0),
    Column("first_seen", String),
    Column("last_seen", String),
    PrimaryKeyConstraint("kind", "alias_folded"),
)
opinion = Table(
    "opinion", metadata,
    Column("doc_key", String, primary_key=True),
    Column("scope", String, nullable=False),
    Column("doc_id", String),
    Column("headline", Text),
    Column("content", Text),
    Column("summary", Text),
    Column("source", String),
    Column("pub_type", String),
    Column("pub_time", String, nullable=False),
    Column("pub_date", String, nullable=False),
    Column("country_iso3", String),
    Column("province_code", String),
    Column("city", String),
    Column("url", Text),
    Column("like_cnt", Integer),
    Column("forward_cnt", Integer),
    Column("reply_cnt", Integer),
    Column("view_cnt", Integer),
    Index("ix_opinion_pub_date", "pub_date"),
    Index("ix_opinion_country", "country_iso3"),
    Index("ix_opinion_province", "province_code"),
)
opinion_pathogen = Table(
    "opinion_pathogen", metadata,
    Column("doc_key", String, nullable=False),
    Column("pathogen_code", String, nullable=False),
    PrimaryKeyConstraint("doc_key", "pathogen_code"),
    Index("ix_opinion_pathogen_code", "pathogen_code"),
)
flu_warning = Table(
    "flu_warning", metadata,
    Column("id", Integer, primary_key=True),
    Column("region_code", String), Column("region_name", String),
    Column("record_type", String), Column("forecast_type", String),
    Column("year", Integer), Column("week", Integer),
    Column("start_date", String), Column("end_date", String),
    Column("origin_year", Integer), Column("origin_week", Integer),
    Column("forecast_origin_date", String), Column("horizon", Integer),
    Column("actual_rate", Float), Column("predicted_rate", Float),
    Column("threshold_rate", Float), Column("level_code", Integer), Column("level_name", String),
    Column("is_alarm", Integer), Column("risk_score", Float),
    Column("model_version", String), Column("rule_version", String),
    Column("source_metadata", Text),
)
sync_log = Table(
    "sync_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("started_at", String), Column("finished_at", String), Column("status", String),
    Column("rows_domestic", Integer), Column("rows_overseas", Integer), Column("rows_warning", Integer),
    Column("unmatched", Integer), Column("skipped", Integer), Column("error", Text),
)
meta_kv = Table(
    "meta_kv", metadata,
    Column("key", String, primary_key=True),
    Column("value", Text),
)
