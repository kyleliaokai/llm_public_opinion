from sqlalchemy import (Boolean, Column, Float, Index, Integer, MetaData, PrimaryKeyConstraint, String, Table,
                        Text)

metadata = MetaData()

query_result_cache = Table(
    "query_result_cache", metadata,
    Column("namespace", String, primary_key=True),
    Column("cache_key", String, primary_key=True),
    Column("expires_at", Float, nullable=False),
    Column("payload", Text, nullable=False),
)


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
daily_count = Table(
    "daily_count", metadata,
    Column("id", Integer, primary_key=True),
    Column("stat_date", String, nullable=False),
    Column("scope", String),
    Column("keyword", String),
    Column("province_name", String),
    Column("country", String),
    Column("pathogen_code", String),
    Column("country_iso3", String),
    Column("province_code", String),
    Column("opinion_count", Integer, nullable=False),
    Index("ix_daily_count_date", "stat_date"),
    Index("ix_daily_count_pathogen", "pathogen_code"),
    Index("ix_daily_count_region", "country_iso3", "province_code"),
)
volume_warning_run = Table(
    "volume_warning_run", metadata,
    Column("id", String, primary_key=True),
    Column("created_at", String, nullable=False),
    Column("data_as_of", String),
    Column("model_version", String, nullable=False),
    Column("rule_version", String, nullable=False),
    Column("payload", Text, nullable=False),
)
volume_warning_forecast = Table(
    "volume_warning_forecast", metadata,
    Column("run_id", String, primary_key=True),
    Column("keyword", String, primary_key=True),
    Column("target_date", String, primary_key=True),
    Column("origin_date", String, nullable=False),
    Column("predicted_count", Integer, nullable=False),
    Column("lower_count", Integer), Column("upper_count", Integer),
    Column("model", String, nullable=False),
)
volume_warning_alert = Table(
    "volume_warning_alert", metadata,
    Column("run_id", String, primary_key=True),
    Column("keyword", String, primary_key=True),
    Column("stat_date", String, nullable=False),
    Column("level", String, nullable=False),
    Column("actual_count", Integer, nullable=False),
    Column("baseline", Float), Column("watch_threshold", Integer), Column("alert_threshold", Integer),
    Column("reason", Text, nullable=False),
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

result_day_state = Table(
    "result_day_state", metadata,
    Column("dataset", String, primary_key=True),
    Column("stat_date", String, primary_key=True),
    Column("identity", String, nullable=False),
    Column("finished_at", String, nullable=False),
)
result_daily = Table(
    "result_daily", metadata,
    Column("dataset", String, primary_key=True),
    Column("stat_date", String, primary_key=True),
    Column("group_key", String, primary_key=True),
    Column("payload", Text, nullable=False),
)
result_daily_stage = Table(
    "result_daily_stage", metadata,
    Column("dataset", String, primary_key=True),
    Column("stat_date", String, primary_key=True),
    Column("group_key", String, primary_key=True),
    Column("payload", Text, nullable=False),
)

result_partition = Table(
    "result_partition", metadata,
    Column("dataset", String, primary_key=True),
    Column("stat_date", String, primary_key=True),
    Column("identity", String, nullable=False),
    Column("format_version", Integer, nullable=False),
    Column("dictionary_version", String, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("row_count", Integer, nullable=False),
    Column("finished_at", String, nullable=False),
)
result_version = Table(
    "result_version", metadata,
    Column("dataset", String, primary_key=True),
    Column("identity", String, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("published_at", String, nullable=False),
)
result_partition_stage = Table(
    "result_partition_stage", metadata,
    Column("dataset", String, primary_key=True),
    Column("stat_date", String, primary_key=True),
    Column("build_id", String, primary_key=True),
    Column("group_key", String, primary_key=True),
    Column("payload", Text, nullable=False),
)
result_volume = Table(
    "result_volume", metadata,
    Column("stat_date", String, primary_key=True),
    Column("group_key", String, primary_key=True),
    Column("scope", String),
    Column("keyword", String),
    Column("country", String),
    Column("province_name", String),
    Column("country_iso3", String),
    Column("province_code", String),
    Column("pathogen_code", String),
    Column("opinion_count", Integer),
    Index("ix_result_volume_pathogen_date", "pathogen_code", "stat_date"),
    Index("ix_result_volume_region_date", "country_iso3", "province_code", "stat_date"),
    Index("ix_result_volume_keyword_date", "keyword", "stat_date"),
)
result_volume_stage = Table(
    "result_volume_stage", metadata,
    Column("build_id", String, primary_key=True),
    Column("stat_date", String, primary_key=True),
    Column("group_key", String, primary_key=True),
    Column("scope", String),
    Column("keyword", String),
    Column("country", String),
    Column("province_name", String),
    Column("country_iso3", String),
    Column("province_code", String),
    Column("pathogen_code", String),
    Column("opinion_count", Integer),
)

result_pending_state = Table(
    "result_pending_state", metadata,
    Column("stat_date", String, primary_key=True),
    Column("identity", String, nullable=False),
    Column("dictionary_version", String, nullable=False),
    Column("finished_at", String, nullable=False),
)
result_pending = Table(
    "result_pending", metadata,
    Column("stat_date", String, primary_key=True),
    Column("kind", String, primary_key=True),
    Column("alias_folded", String, primary_key=True),
    Column("alias_raw", String, nullable=False),
    Column("scope", String, nullable=False),
    Column("count", Integer, nullable=False),
)
result_pending_stage = Table(
    "result_pending_stage", metadata,
    Column("build_id", String, primary_key=True),
    Column("kind", String, primary_key=True),
    Column("alias_folded", String, primary_key=True),
    Column("alias_raw", String, nullable=False),
    Column("scope", String, nullable=False),
    Column("count", Integer, nullable=False),
)

veracity_daily = Table(
    "veracity_daily", metadata,
    Column("stat_date", String, nullable=False),
    Column("group_key", String, nullable=False),
    Column("scope", String, nullable=False),
    Column("country_iso3", String, nullable=False),
    Column("province_code", String, nullable=False),
    Column("source", String, nullable=False),
    Column("pathogens", Text, nullable=False),
    Column("label", String, nullable=False),
    Column("symptoms", Text, nullable=False),
    Column("sample_count", Integer, nullable=False),
    Column("scored_count", Integer, nullable=False),
    PrimaryKeyConstraint("stat_date", "group_key"),
    Index("ix_veracity_region_date", "country_iso3", "province_code", "stat_date"),
)
veracity_summary_index = Index("ix_veracity_summary_date", veracity_daily.c.stat_date, veracity_daily.c.source,
                               veracity_daily.c.pathogens, veracity_daily.c.label, veracity_daily.c.sample_count)
veracity_day_state = Table(
    "veracity_day_state", metadata,
    Column("stat_date", String, primary_key=True),
    Column("fingerprint", String, nullable=False),
    Column("sample_count", Integer, nullable=False),
    Column("finished_at", String, nullable=False),
)

ingest_job = Table(
    "ingest_job", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("task", String, nullable=False),
    Column("identity", String, nullable=False),
    Column("started_at", String, nullable=False),
    Column("heartbeat_at", String, nullable=False),
    Column("finished_at", String),
    Column("status", String, nullable=False),
    Column("details", Text, nullable=False),
    Index("ix_ingest_job_task", "task", "id"),
)
