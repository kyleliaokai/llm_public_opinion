"""Manual sync: `cd backend && .venv/bin/python -m app.sync`"""
import logging

from app.core.config import Settings
from app.dicts.seed import SEEDS_DIR, seed_dicts
from app.store.db import init_schema, make_engine
from app.providers.results import ResultSource
from app.sync.monitor import run_result_monitor
from app.sync.result_cache import run_result_counts


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    if settings.offline:
        print("OFFLINE=true，未查询远程结果表")
        return
    engine = make_engine(settings.local_db_path)
    init_schema(engine)
    seed_dicts(engine, SEEDS_DIR)
    try:
        source = ResultSource(settings, engine=engine, read_timeout=settings.mysql_read_timeout)
        print(run_result_monitor(engine, source))
        run_result_counts(engine, ResultSource(settings, engine=engine,
                                             read_timeout=settings.result_count_timeout_seconds))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
