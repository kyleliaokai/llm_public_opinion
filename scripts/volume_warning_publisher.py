"""Publisher source, embedded with its algorithm and dictionaries in the ingestion script.

Only reads published daily counts. Writes solely to the volume prediction
result table; never imports torch, scans MongoDB, or changes clinical warnings.
"""
import argparse
import hashlib
import json
import logging
import os
import re
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pymysql
import pymysql.cursors

from volume_warning_bundle.volume_warning import FORECAST_VERSION, GRADE_VERSION, LOOKBACK_DAYS, MODEL_VERSION, RULE_VERSION
from volume_warning_bundle.volume_publication import INPUT_POLICY, SCHEMA_VERSION, aggregate_series, day_snapshots, fill_published_zero_days
from volume_warning_bundle.normalize import Normalizer, fold
from volume_warning_bundle.forecast_table import COLUMNS, stored_values

log = logging.getLogger(__name__)
ROOT = Path(__file__).with_name("volume_warning_bundle")


def resource_json(name):
    embedded = globals().get("_EMBEDDED_DATA")
    return embedded[name] if embedded is not None else json.loads((ROOT / name).read_text(encoding="utf-8"))


DICTIONARY = resource_json("volume_keywords_zh.json")
CATEGORIES = {item["keyword"]: item["category"] for item in DICTIONARY["entries"]}
CANONICAL_KEYWORDS = {word.casefold(): word for word in CATEGORIES}
DICTIONARY_VERSION = hashlib.sha256(json.dumps(DICTIONARY, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def canonical_keyword(raw):
    return CANONICAL_KEYWORDS.get(raw.strip().casefold())


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", value):
        raise ValueError("数据库名和表名必须只包含英文字母、数字和下划线")
    return "`" + value + "`"


def result_table(config):
    database = identifier(config["database"])
    result = os.getenv("TARGET_VOLUME_WARNING_TABLE", "public_opinion_volume_warning_daily")
    return database + "." + identifier(result)


def schema(config):
    result = result_table(config)
    return [f"""CREATE TABLE IF NOT EXISTS {result} (
      origin_date DATE NOT NULL, country_code VARCHAR(3) NOT NULL, province_code VARCHAR(6) NOT NULL,
      keyword VARCHAR(64) NOT NULL, generated_at VARCHAR(40) NOT NULL,
      forecast_date JSON NULL, forecast_value JSON NULL, forecast_warning_grade JSON NULL,
      PRIMARY KEY (country_code, province_code, keyword, origin_date), INDEX ix_origin (origin_date)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin"""]


def normalizer():
    countries, provinces = {}, {}
    for item in resource_json("provinces.json"):
        for alias in [*item["aliases"], item["code"]]:
            provinces[fold(alias)] = item["code"]
            if item["code"] in {"710000", "810000", "820000"}:
                countries.setdefault(fold(alias), ("CHN", item["code"]))
    for item in resource_json("countries.json"):
        for alias in item["aliases"]:
            countries.setdefault(fold(alias), (item["iso3"], None))
    return Normalizer({}, countries, provinces)


def input_signature(publications, origin, source_identity, mapping_version):
    first = origin - timedelta(days=LOOKBACK_DAYS)
    revisions = [(str(row["stat_date"])[:10], row["revision"]) for row in publications
                 if first.isoformat() <= str(row["stat_date"])[:10] <= origin.isoformat()]
    value = [source_identity, mapping_version, SCHEMA_VERSION, MODEL_VERSION, RULE_VERSION, GRADE_VERSION, FORECAST_VERSION, INPUT_POLICY, DICTIONARY_VERSION, revisions]
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def publish_day(connection, config, origin, rows):
    """Replace exactly one day's results atomically; failures preserve old results."""
    result = result_table(config)
    stamp = datetime.now(timezone.utc).isoformat()
    values = []
    for row in rows:
        if row["origin_date"] != origin.isoformat():
            raise ValueError("预测结果起点不一致")
        values.append(stored_values(row, stamp))
    connection.begin()
    try:
        with connection.cursor() as cursor:
            cursor.execute(f"DELETE FROM {result} WHERE origin_date=%s", (origin,))
            if values:
                cursor.executemany(f"INSERT INTO {result} ({','.join(COLUMNS)}) "
                                   "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", values)
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def run(config, source_table, source_publication, start, end, *, write=False, schema_only=False, force=False):
    if schema_only and not write:
        raise ValueError("建表需要 --write-mysql")
    if not schema_only and (start is None or end is None or start > end):
        raise ValueError("请同时指定有效的 --start 和 --end")
    today = datetime.now(timezone(timedelta(hours=8))).date()
    if not schema_only and end >= today:
        raise ValueError("预测起点只能选择北京时间昨天及之前的完整日")
    target = result_table(config)
    source = identifier(config["database"]) + "." + identifier(source_table)
    published = identifier(config["database"]) + "." + identifier(source_publication)
    if len({target, source, published}) != 3:
        raise ValueError("预测结果表不得覆盖声量表或上游发布表")
    connection = pymysql.connect(**{**config, "cursorclass": pymysql.cursors.DictCursor, "autocommit": False})
    lock = "volume_prediction:" + hashlib.sha256(target.encode()).hexdigest()[:40]
    acquired = False
    try:
        if write:
            with connection.cursor() as cursor:
                cursor.execute("SELECT GET_LOCK(%s,0) AS acquired", (lock,))
                acquired = cursor.fetchone()["acquired"] == 1
                if not acquired:
                    raise RuntimeError("另一个声量预测发布任务正在运行，请稍后重试")
                for statement in schema(config):
                    cursor.execute(statement)
                for qualified in (target,):
                    name = qualified.split(".")[-1].strip("`")
                    cursor.execute("SELECT ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
                                   (config["database"], name))
                    row = cursor.fetchone()
                    if not row or row["ENGINE"].lower() != "innodb":
                        raise ValueError("预测表必须使用 InnoDB，未发布结果")
            connection.commit()
        if schema_only:
            return {"published_days": 0, "skipped_days": 0, "result_rows": 0, "schema_only": True}
        first = start - timedelta(days=LOOKBACK_DAYS)
        version_sql = (f"SELECT stat_date, revision FROM {published} WHERE status=%s AND schema_version=%s "
                       "AND stat_date BETWEEN %s AND %s ORDER BY stat_date")
        parameters = ("published", 2, first, end)
        connection.begin()
        with connection.cursor() as cursor:
            cursor.execute(version_sql, parameters)
            publications = list(cursor.fetchall())
            ready = {str(row["stat_date"])[:10] for row in publications}
            day = start
            while day <= end:
                if day.isoformat() not in ready:
                    raise ValueError(f"{day} 的日数据尚未完整发布，未生成该范围预测；请先完成日入库")
                day += timedelta(days=1)
        mapper = normalizer()
        identity = [config.get("host"), config.get("port"), config["database"], source_table, source_publication]
        plan = []
        day = start
        while day <= end:
            revision = input_signature(publications, day, identity, mapper.version())
            plan.append((day, revision))
            day += timedelta(days=1)
        log.info("声量预测读取已发布日汇总：%s 至 %s；待生成 %s 天", first, end, len(plan))
        # Stream already aggregated source groups, never raw news or classification records.
        with connection.cursor(pymysql.cursors.SSDictCursor) as cursor:
            cursor.execute(f"SELECT d.stat_date,d.keyword,d.country,d.province_name,SUM(d.opinion_count) AS opinion_count "
                           f"FROM {source} AS d JOIN {published} AS p ON p.stat_date=d.stat_date "
                           "WHERE p.status=%s AND p.schema_version=%s AND d.stat_date BETWEEN %s AND %s "
                           "AND d.volume_type = 'true' AND d.opinion_count >= 0 "
                           "GROUP BY d.stat_date,d.keyword,d.country,d.province_name",
                           parameters)
            series = aggregate_series(cursor, mapper, CATEGORIES, canonical_keyword)
        # Match a single-day run even when later dates introduce new keywords.
        observed = {key: sorted(counts) for key, counts in series.items()}
        series = fill_published_zero_days(series, ready)
        connection.rollback()
        thresholds, count = {}, 0
        for index, (origin, revision) in enumerate(plan, 1):
            stamp = origin.isoformat()
            lower = (origin - timedelta(days=LOOKBACK_DAYS)).isoformat()
            active = {}
            for key, dates in observed.items():
                pos = bisect_right(dates, stamp)
                if pos and dates[pos - 1] >= lower:
                    active[key] = series[key]
            rows = list(day_snapshots(active, origin, CATEGORIES, thresholds))
            for row in rows:
                row['payload']['input_policy'] = INPUT_POLICY
            if write:
                # Detect upstream revisions changed since the snapshot was read.
                with connection.cursor() as cursor:
                    cursor.execute(version_sql, parameters)
                    current = list(cursor.fetchall())
                connection.rollback()
                if input_signature(current, origin, identity, mapper.version()) != revision:
                    raise ValueError(f"{origin} 的输入已变更，保留已有预测，请重新运行")
                publish_day(connection, config, origin, rows)
            count += len(rows)
            log.info("声量预测%s %s：%s 组；%s/%s 天", "已发布" if write else "预览", origin, len(rows), index, len(plan))
        return {"published_days" if write else "preview_days": len(plan), "skipped_days": 0, "result_rows": count}
    finally:
        try:
            connection.rollback()
            if acquired:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT RELEASE_LOCK(%s)", (lock,))
        finally:
            connection.close()


def command(argv, config, source_table, source_publication):
    parser = argparse.ArgumentParser(description="从 MySQL 已发布日声量生成声量预测；不加载分类模型、不读取 MongoDB")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--schema-only", action="store_true")
    parser.add_argument("--write-mysql", action="store_true", help="创建结果表并按天事务发布；省略则只读预览")
    parser.add_argument("--force", action="store_true", help="兼容旧命令；现在始终重新生成并按日期替换所选结果")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    result = run(config, source_table, source_publication, args.start, args.end,
                 write=args.write_mysql, schema_only=args.schema_only, force=args.force)
    print(json.dumps(result, ensure_ascii=False))
    return 0


def publish_after_daily(args, config, source_table, source_publication):
    if not args.write_mysql or args.dry_run or args.limit:
        return
    if args.start:
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end or args.start)
    else:
        # All-history commands publish the existing completed range explicitly.
        connection = pymysql.connect(**{**config, "cursorclass": pymysql.cursors.DictCursor})
        try:
            with connection.cursor() as cursor:
                table = identifier(config["database"]) + "." + identifier(source_publication)
                cursor.execute(f"SELECT MIN(stat_date) AS first,MAX(stat_date) AS latest FROM {table} "
                               "WHERE status=%s AND schema_version=%s", ("published", 2))
                row = cursor.fetchone()
                if not row or not row["first"]:
                    return
                start, end = (date.fromisoformat(str(row[key])[:10]) for key in ("first", "latest"))
        finally:
            connection.close()
    if start > end:
        return
    run(config, source_table, source_publication, start, end, write=True)
