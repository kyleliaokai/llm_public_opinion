import hashlib
import json
from pathlib import Path

from app.dicts.normalize import fold, keyword_aliases

_DATA = json.loads(Path(__file__).with_name("volume_keywords_zh.json").read_text(encoding="utf-8"))
PATHOGENS = {item["keyword"]: item for item in _DATA["entries"] if item["category"] == "pathogen"}
SYMPTOMS = tuple(item["keyword"] for item in _DATA["entries"] if item["category"] == "symptom")
KEYWORD_CATEGORY = {entry["keyword"]: entry["category"] for entry in _DATA["entries"]}
KEYWORD_DICTIONARY = tuple({"keyword": word, "category": category} for word, category in KEYWORD_CATEGORY.items())
KEYWORD_OPTIONS = tuple(KEYWORD_CATEGORY)
KEYWORD_ALIASES = keyword_aliases(_DATA["entries"])
DICTIONARY_VERSION = hashlib.sha256(json.dumps(_DATA, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def canonical_keyword(raw):
    return KEYWORD_ALIASES.get(fold(raw or ""))


def matching_aliases(keywords):
    selected = set(keywords)
    return [alias for alias, word in KEYWORD_ALIASES.items() if word in selected]
