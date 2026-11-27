"""Migrations on an empty database from several processes at once (uvicorn --workers 2, D-031)."""
import threading

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from conftest import TEST_DB

pytestmark = pytest.mark.db
SCHEMA = "migrate_race"


def test_parallel_starts_apply_each_migration_once(monkeypatch):
    from app import db
    with psycopg.connect(TEST_DB, autocommit=True) as c:
        c.execute(f"drop schema if exists {SCHEMA} cascade")
        c.execute(f"create schema {SCHEMA}")
    fresh = ConnectionPool(TEST_DB, min_size=4, max_size=4, open=True,
                           kwargs={"row_factory": dict_row, "autocommit": False, "options": f"-c search_path={SCHEMA}"})
    monkeypatch.setattr(db, "pool", fresh)
    start, errors = threading.Barrier(4), []

    def boot():
        start.wait()
        try:
            db.migrate()
        except Exception as e:      # noqa: BLE001 — the test reports whatever a start raised
            errors.append(e)

    try:
        threads = [threading.Thread(target=boot) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        assert errors == []
        with fresh.connection() as c:
            names = [r["name"] for r in c.execute("select name from schema_migrations order by name")]
        assert names == sorted(f.name for f in db.MIGRATIONS.glob("*.sql"))
    finally:
        fresh.close()
        with psycopg.connect(TEST_DB, autocommit=True) as c:
            c.execute(f"drop schema if exists {SCHEMA} cascade")
