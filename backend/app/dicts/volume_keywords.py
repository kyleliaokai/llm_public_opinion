import hashlib
import json
from pathlib import Path

_DATA = json.loads(Path(__file__).with_name("volume_keywords_zh.json").read_text(encoding="utf-8"))
KEYWORD_DICTIONARY = tuple(_DATA["entries"])
KEYWORD_CATEGORY = {entry["keyword"]: entry["category"] for entry in KEYWORD_DICTIONARY}
KEYWORD_OPTIONS = tuple(KEYWORD_CATEGORY)
DICTIONARY_VERSION = hashlib.sha256(json.dumps(_DATA, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
