import hashlib
import json
import math
import posixpath
import re
import time
from dataclasses import dataclass
from datetime import date
from tempfile import TemporaryFile

import pyarrow.parquet as pq

from app.core.config import Settings

COLUMNS = ("stat_date", "region", "country", "province", "keywords", "source", "status", "score", "error")
CLASSIFIER_KEYS = ("version", "weights", "threshold", "dtype", "max_length", "hypotheses", "mapping")


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class ClassificationDay:
    day: date
    revision: str
    path: str
    stamp: tuple[int, int]
    reviews: tuple[tuple[str, tuple[int, int]], ...]


class ClassificationSource:
    def __init__(self, settings: Settings, sftp=None, heartbeat=None, completed=None, scan_after=None, retry_days=()):
        self._settings = settings
        self._sftp = sftp
        self._root = posixpath.normpath(settings.publication_sftp_root)
        self._days = {}
        self._heartbeat = heartbeat
        self._completed = completed
        self.scan_after = scan_after
        self.retry_days = set(retry_days)
        self.unchecked_days = 0
        self.timings = {"transfer_seconds": 0.0, "decode_seconds": 0.0, "aggregate_seconds": 0.0}

    def news_identity(self) -> str:
        return _digest(("classification-parquet-v1", self._settings.publication_ssh_host,
                        self._settings.publication_ssh_port, self._settings.publication_ssh_user, self._root))

    def news_date_bounds(self):
        return (min(self._days), max(self._days)) if self._days else None

    def _stamp(self, path: str) -> tuple[int, int]:
        info = self._sftp.stat(path)
        return info.st_size, info.st_mtime

    def list_published(self, start: date | None = None, end: date | None = None) -> dict:
        if not self._settings.publication_sftp_root.startswith("/"):
            raise ValueError("PUBLICATION_SFTP_ROOT 必须是 SFTP 绝对目录")
        work = posixpath.join(self._root, "_state/work")
        try:
            profiles = sorted(name for name in self._sftp.listdir(work) if re.fullmatch(r"[0-9a-f]{64}", name))
        except FileNotFoundError:
            profiles = []
        names = [name for name in sorted(self._sftp.listdir(self._root))
                 if re.fullmatch(r"\d{4}-\d{2}-\d{2}", name)
                 and (not start or name >= start.isoformat()) and (not end or name <= end.isoformat())]
        if self._completed is not None:
            missing = [name for name in names if name not in self._completed]
            pending = [name for name in missing if not self.scan_after or name > self.scan_after]
            pending += [name for name in missing if self.scan_after and name <= self.scan_after]
            limit = self._settings.veracity_sync_max_days
            recent = names[-min(2, limit - 1):] if limit > 1 else []
            older = [name for name in (pending or names) if name not in recent]
            if not pending and self.scan_after:
                older = [name for name in older if name > self.scan_after] + [name for name in older if name <= self.scan_after]
            chosen = older[:limit - len(recent)]
            if chosen:
                self.scan_after = chosen[-1]
            selected = set(chosen + recent)
            retries = [name for name in names if name in self.retry_days]
            if retries:
                selected = set((retries + [name for name in recent + chosen if name not in self.retry_days])[:limit])
            self.unchecked_days = len(set(missing) - selected)
            names = [name for name in names if name in selected]
        result = {}
        for name in names:
            if self._heartbeat:
                self._heartbeat()
            day = date.fromisoformat(name)
            path = posixpath.join(self._root, name, "classification.parquet")
            try:
                stamp = self._stamp(path)
            except FileNotFoundError:
                continue
            reviews = []
            for profile in profiles:
                review = posixpath.join(work, profile, "daily", name, "_state/review.json")
                try:
                    reviews.append((review, self._stamp(review)))
                except FileNotFoundError:
                    continue
            revision = _digest(("classification-label-v2", stamp, reviews))
            result[day] = ClassificationDay(day, revision, path, stamp, tuple(reviews))
        self._days = result
        return result

    def verify(self, publication: ClassificationDay) -> None:
        for path, expected in ((publication.path, publication.stamp), *publication.reviews):
            if self._stamp(path) != expected:
                raise ValueError(f"{publication.day} 分类文件或规则已变化，保留原统计，等待下次重算")

    def _policy(self, publication: ClassificationDay, contract: dict) -> tuple[float, float]:
        policies = set()
        for path, stamp in publication.reviews:
            if stamp[0] > 2 * 1024 * 1024:
                raise ValueError("分类规则记录超过大小限制")
            with self._sftp.open(path, "rb") as stream:
                review = json.loads(stream.read(2 * 1024 * 1024 + 1).decode("utf-8-sig"))
            signature = review.get("classification", {})
            profile = {key: value for key, value in signature.items()
                       if key not in ("scan_publication_day", "daily_query_version")}
            if _digest(profile) != contract.get("cache_profile_fingerprint"):
                continue
            classifier = _digest({key: signature.get(key) for key in CLASSIFIER_KEYS})
            if classifier != contract.get("classifier_fingerprint"):
                raise ValueError("Parquet 模型版本与分类规则不一致")
            if signature.get("scan_publication_day") != publication.day.isoformat():
                raise ValueError("分类规则日期与 Parquet 日期不一致")
            policy = review.get("news_policy", {})
            true_min, doubtful_min = policy.get("true_min"), policy.get("doubtful_min")
            if (type(true_min) not in (int, float) or type(doubtful_min) not in (int, float)
                    or not 0 <= doubtful_min <= true_min <= 1):
                raise ValueError("分类规则缺少有效的真／存疑阈值")
            if signature.get("threshold") != true_min:
                raise ValueError("分类阈值与模型规则不一致")
            policies.add((true_min, doubtful_min))
        if len(policies) != 1:
            raise ValueError("没有匹配的分类规则，或同一天存在冲突阈值")
        return policies.pop()

    def fetch_veracity_groups(self, day: date, normalizer):
        from app.sync.classification_batch import aggregate_batch

        publication = self._days[day]
        if not 8 <= publication.stamp[0] <= self._settings.veracity_max_file_mb * 1024 * 1024:
            raise ValueError("Parquet 文件为空、损坏或超过单日文件大小限制")
        deadline = time.monotonic() + self._settings.veracity_day_timeout_seconds

        def progress(received=0, total=0):
            if self._heartbeat:
                self._heartbeat()
            if time.monotonic() > deadline:
                raise TimeoutError("单日分类统计超过时间限制，保留旧统计，下次重试")

        self.verify(publication)
        with TemporaryFile() as stream:
            started = time.perf_counter()
            received = self._sftp.getfo(publication.path, stream, callback=progress,
                                       max_concurrent_prefetch_requests=32)
            self.timings["transfer_seconds"] = time.perf_counter() - started
            self.timings["bytes"] = received
            if received != publication.stamp[0]:
                raise ValueError("Parquet 下载大小与发布记录不一致")
            self.verify(publication)
            stream.seek(-8, 2)
            footer = stream.read(8)
            if footer[4:] != b"PAR1" or int.from_bytes(footer[:4], "little") > 16 * 1024 * 1024:
                raise ValueError("Parquet 页脚无效或超过大小限制")
            stream.seek(0)
            started = time.perf_counter()
            parquet = pq.ParquetFile(stream, thrift_string_size_limit=16 * 1024 * 1024,
                                     thrift_container_size_limit=1000000)
            contract = json.loads((parquet.metadata.metadata or {}).get(b"opinion_classification", b"{}"))
            if contract.get("format") != 1 or contract.get("complete") is not True:
                raise ValueError("Parquet 尚未完成分类或版本不支持")
            if not set(COLUMNS).issubset(parquet.schema_arrow.names):
                raise ValueError("Parquet 缺少必要的分类字段")
            has_labels = "classification_label" in parquet.schema_arrow.names
            columns = [*COLUMNS, "classification_label"] if has_labels else list(COLUMNS)
            thresholds = None if has_labels else self._policy(publication, contract)
            self.timings["decode_seconds"] += time.perf_counter() - started
            count = 0
            batches = iter(parquet.iter_batches(batch_size=max(10000, self._settings.veracity_batch_size),
                                                columns=columns, use_threads=False))
            while True:
                progress()
                started = time.perf_counter()
                batch = next(batches, None)
                self.timings["decode_seconds"] += time.perf_counter() - started
                if batch is None:
                    break
                started = time.perf_counter()
                groups = list(aggregate_batch(batch, day, normalizer, thresholds))
                self.timings["aggregate_seconds"] += time.perf_counter() - started
                count += batch.num_rows
                yield groups
            if count != parquet.metadata.num_rows:
                raise ValueError("Parquet 读取行数与元数据不一致")
        self.verify(publication)

    def fetch_veracity_day(self, day: date):
        publication = self._days[day]
        if not 8 <= publication.stamp[0] <= self._settings.veracity_max_file_mb * 1024 * 1024:
            raise ValueError("Parquet 文件为空、损坏或超过单日文件大小限制")
        deadline = time.monotonic() + self._settings.veracity_day_timeout_seconds
        self.verify(publication)
        with self._sftp.open(publication.path, "rb") as stream:
            stream.seek(-8, 2)
            footer = stream.read(8)
            if (len(footer) != 8 or footer[4:] != b"PAR1"
                    or int.from_bytes(footer[:4], "little") > 16 * 1024 * 1024):
                raise ValueError("Parquet 页脚无效或超过大小限制")
            stream.seek(0)
            parquet = pq.ParquetFile(stream, pre_buffer=False, buffer_size=65536,
                                     thrift_string_size_limit=16 * 1024 * 1024,
                                     thrift_container_size_limit=1000000)
            contract = json.loads((parquet.metadata.metadata or {}).get(b"opinion_classification", b"{}"))
            if contract.get("format") != 1 or contract.get("complete") is not True:
                raise ValueError("Parquet 尚未完成分类或版本不支持")
            if not set(COLUMNS).issubset(parquet.schema_arrow.names):
                raise ValueError("Parquet 缺少必要的分类字段")
            has_labels = "classification_label" in parquet.schema_arrow.names
            columns = [*COLUMNS, "classification_label"] if has_labels else list(COLUMNS)
            if not has_labels:
                true_min, doubtful_min = self._policy(publication, contract)
            count = 0
            for batch in parquet.iter_batches(batch_size=self._settings.veracity_batch_size,
                                               columns=columns, use_threads=False):
                if self._heartbeat:
                    self._heartbeat()
                if time.monotonic() > deadline:
                    raise TimeoutError("单日分类统计超过时间限制，保留旧统计，下次重试")
                for row in batch.to_pylist():
                    if row["stat_date"] != day:
                        raise ValueError("Parquet 存在其他日期或无日期记录，不能计入当天统计")
                    score = row["score"]
                    valid = (row["status"] in (0, 1) and not row["error"]
                             and type(score) in (int, float) and math.isfinite(score) and 0 <= score <= 1)
                    label = "未分类"
                    if has_labels:
                        label = row["classification_label"]
                        if label == "待处理":
                            label = "未分类"
                        if label not in ("真", "存疑", "假", "未分类"):
                            raise ValueError("Parquet 包含不支持的分类标签")
                    elif valid:
                        label = "真" if score >= true_min else "存疑" if score >= doubtful_min else "假"
                    keywords = row["keywords"] or []
                    if not isinstance(keywords, list) or any(not isinstance(word, str) for word in keywords):
                        raise ValueError("Parquet 关键字字段必须是文本列表")
                    count += 1
                    yield {"scope": {"china": "domestic", "world": "overseas"}.get(row["region"], "unknown"),
                           "country": row["country"], "province": row["province"],
                           "source": row["source"], "keyword": ";".join(keywords),
                           "classification_label": label, "classification_score": score if valid else None}
            if count != parquet.metadata.num_rows:
                raise ValueError("Parquet 读取行数与元数据不一致")
        self.verify(publication)
