import hashlib
import json
import posixpath
import re
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Publication:
    day: date
    revision: str
    path: str
    files: tuple[tuple[str, str], ...]


class PublicationSource:
    def __init__(self, sftp, root: str):
        if not root or not root.startswith("/"):
            raise ValueError("PUBLICATION_SFTP_ROOT 必须是 SFTP 绝对目录")
        self._sftp = sftp
        self._root = posixpath.normpath(root)

    def _read(self, path: str) -> dict:
        with self._sftp.open(path, "rb") as stream:
            raw = stream.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError("发布记录超过大小限制")
        value = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError("发布记录格式错误")
        return value

    def _parse(self, path: str, day: date) -> Publication | None:
        review = self._read(path)
        item = review.get("days", {}).get(day.isoformat(), {})
        if item.get("publication_status") != "published":
            return None
        mode = review.get("news_write_mode", review.get("write_mode"))
        if mode not in ("replace", "append", "upsert"):
            raise ValueError("发布记录缺少有效新闻写入方式")
        files = []
        for name, field in (("news_daily_domestic.csv", "sha256"),
                            ("news_daily_overseas.csv", "overseas_sha256")):
            digest = item.get(field, "")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("已发布记录缺少有效文件摘要")
            files.append((posixpath.join(self._root, day.isoformat(), name), digest))
        value = {"day": day.isoformat(), "mode": mode, "item": item,
                 "classification": review.get("classification"), "news_policy": review.get("news_policy")}
        revision = hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return Publication(day, revision, path, tuple(files))

    def list_published(self, start: date | None = None, end: date | None = None) -> dict[date, Publication]:
        work = posixpath.join(self._root, "_state/work")
        result = {}
        for group in sorted(self._sftp.listdir(work)):
            if not re.fullmatch(r"[0-9a-f]{64}", group):
                continue
            daily = posixpath.join(work, group, "daily")
            try:
                names = self._sftp.listdir(daily)
            except FileNotFoundError:
                continue
            for name in sorted(names):
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", name):
                    continue
                day = date.fromisoformat(name)
                if (start and day < start) or (end and day > end):
                    continue
                path = posixpath.join(daily, name, "_state/review.json")
                try:
                    publication = self._parse(path, day)
                except FileNotFoundError:
                    continue
                if publication is None:
                    continue
                existing = result.get(day)
                if existing and existing.revision != publication.revision:
                    raise ValueError(f"{day} 存在多个冲突的已发布版本，请先核对上游记录")
                result[day] = publication
        return result

    def verify(self, publication: Publication) -> None:
        before = self._parse(publication.path, publication.day)
        if before != publication:
            raise ValueError(f"{publication.day} 发布记录已变化，暂不提交统计")
        for path, expected in publication.files:
            digest = hashlib.sha256()
            with self._sftp.open(path, "rb") as stream:
                while chunk := stream.read(65536):
                    digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ValueError(f"{publication.day} 发布文件与记录不一致，暂不提交统计")
        if self._parse(publication.path, publication.day) != publication:
            raise ValueError(f"{publication.day} 校验期间发布记录已变化")
