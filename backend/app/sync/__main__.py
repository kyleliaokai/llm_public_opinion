"""Manual sync: `cd backend && .venv/bin/python -m app.sync`"""
import logging

from app.core.config import Settings
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.store.db import init_schema, make_engine
from app.sync.runner import run_sync
from app.sync.source import MySQLSource


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    engine = make_engine(settings.local_db_path)
    init_schema(engine)
    seed_dicts(engine, SEEDS_DIR)
    print(run_sync(engine, MySQLSource(settings)))


if __name__ == "__main__":
    main()
