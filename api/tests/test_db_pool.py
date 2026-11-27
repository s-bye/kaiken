"""The DB pool survives connections that Postgres closed while they sat idle."""
import psycopg
import pytest

from conftest import TEST_DB

pytestmark = pytest.mark.db


def test_a_closed_idle_connection_is_replaced(client):
    with psycopg.connect(TEST_DB, autocommit=True) as c:      # like a Postgres restart: every other session goes
        c.execute("""select pg_terminate_backend(pid) from pg_stat_activity
                     where datname = current_database() and pid <> pg_backend_pid() and usename = current_user""")
    assert client.get("/healthz").status_code == 200
