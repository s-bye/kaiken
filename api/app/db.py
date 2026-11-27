from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

# check: a connection is tested before it is handed out, so one that Postgres closed while it sat idle (a restart,
# an admin terminating it) is replaced instead of failing the request with a 500
pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=config.settings.database.pool_max_size, open=False,
                      kwargs={"row_factory": dict_row, "autocommit": False}, check=ConnectionPool.check_connection)

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def migrate():
    with pool.connection() as c:
        # the lock first: processes starting together (uvicorn --workers 2 on an empty database) would otherwise
        # race on `create table if not exists`, which is not safe under concurrency
        c.execute("select pg_advisory_xact_lock(4242)")
        c.execute("create table if not exists schema_migrations (name text primary key, applied_at timestamptz default now())")
        done = {r["name"] for r in c.execute("select name from schema_migrations")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name in done:
                continue
            c.execute(f.read_text(encoding="utf-8"))  # Windows' default locale encoding garbles Cyrillic
            c.execute("insert into schema_migrations(name) values (%s)", (f.name,))
            print(f"migration applied: {f.name}", flush=True)
        c.commit()
