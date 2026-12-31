"""Build and validate an hourly analytical snapshot without Docker or API restart."""
import json
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.core.config import Settings
from app.embedded.build import build_snapshot
from app.store.db import make_engine


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    settings = Settings()
    engine = make_engine(settings.local_db_path)
    try:
        result = build_snapshot(settings, engine)
        print(json.dumps(result, ensure_ascii=True, indent=2))
    finally:
        engine.dispose()
