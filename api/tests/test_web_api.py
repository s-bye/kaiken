"""Mini App API: Telegram auth and whitelist (R-016), settings, edit and delete (D-022)."""
import time

import pytest

from conftest import FRIEND, OWNER, STRANGER, auth, make_init_data, push, q, send, wallet

pytestmark = pytest.mark.db


@pytest.mark.parametrize("headers, code", [
    ({}, 401),
    ({"Authorization": "tma "}, 401),
    ({"Authorization": "tma " + make_init_data(OWNER).replace("auth_date=", "auth_date=9")}, 401),
    ({"Authorization": "tma " + make_init_data(OWNER, auth_date=int(time.time()) - 200000)}, 401),
    ({"Authorization": "tma " + make_init_data(OWNER, token="1:OTHER")}, 401),
    ({"Authorization": "tma " + make_init_data(STRANGER)}, 403),
])
def test_auth_rejects(client, db, headers, code):
    assert client.get("/api/me", headers=headers).status_code == code
    assert q(db, "select count(*) as n from users")[0]["n"] == 0


def test_first_login_creates_the_user_once(client, db):
    me = client.get("/api/me", headers=auth()).json()
    client.get("/api/me", headers=auth())
    assert me["telegram_user_id"] == OWNER and me["name"] == "Тест"
    assert me["notify"] == ["expense", "unparsed"] and me["notify_custom"] is False
    assert q(db, "select count(*) as n from users")[0]["n"] == 1


def test_users_see_only_their_own_operations(client, db, device):
    send(client, device, push(), event_id="e")
    assert len(client.get("/api/transactions?month=2026-11", headers=auth()).json()) == 1
    assert client.get("/api/transactions?month=2026-11", headers=auth(FRIEND)).json() == []
    tx = q(db, "select id from transactions")[0]["id"]
    assert client.get(f"/api/transactions/{tx}", headers=auth(FRIEND)).status_code == 404
    assert client.delete(f"/api/transactions/{tx}", headers=auth(FRIEND)).status_code == 404


def test_notify_settings(client, db):
    r = client.put("/api/settings/notify", json={"notify": ["income", "expense", "income"]}, headers=auth()).json()
    assert r["notify"] == ["expense", "income"]
    assert client.get("/api/me", headers=auth()).json()["notify_custom"] is True
    assert client.put("/api/settings/notify", json={"notify": ["spam"]}, headers=auth()).status_code == 422
    r = client.put("/api/settings/notify", json={"notify": None}, headers=auth()).json()
    assert r["notify"] == ["expense", "unparsed"]


def test_confirm_and_the_unconfirmed_filter(client, db, device):
    send(client, device, wallet(), event_id="a")
    send(client, device, wallet("100,00 сом", "Cafe"), event_id="b")
    a, b = [r["id"] for r in q(db, "select id from transactions order by id")]
    assert client.patch(f"/api/transactions/{a}", json={"confirmed": True}, headers=auth()).json()["ok"]
    left = client.get("/api/transactions?month=2026-11&unconfirmed=true", headers=auth()).json()
    assert [t["id"] for t in left] == [b]
    assert client.get(f"/api/transactions/{a}", headers=auth()).json()["confirmed_at"] is not None


def test_delete_any_operation_keeps_the_raw_event(client, db, device):
    """Invariant 2 / D-022: deleting an operation never touches raw_events, and reparse doesn't bring it back."""
    send(client, device, push(), event_id="e")
    tx = q(db, "select id from transactions")[0]["id"]
    assert client.delete(f"/api/transactions/{tx}", headers=auth()).json() == {"ok": True}
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 0
    assert q(db, "select count(*) as n from raw_events")[0]["n"] == 1
    assert client.post("/api/reparse", headers=auth()).json() == {"reparsed": 0}
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 0


def test_csv_export_link_is_signed_and_expires(client, db, device):
    send(client, device, push(), event_id="e")
    link = client.get("/api/export-link?month=2026-11", headers=auth()).json()
    path = link["url"].replace("https://tracker.test", "")
    r = client.get(path)
    assert r.status_code == 200 and "Globus" not in r.text.split("\n")[0] and "MBANK" in r.text
    assert client.get(path.replace("uid=", "uid=9")).status_code == 403
    assert client.get(path.replace("month=2026-11", "month=2026-10")).status_code == 403


def test_static_modules_are_revalidated(client, db):
    """The Mini App is ES modules (static/js): a deploy must never mix cached old modules with new ones."""
    page = client.get("/")
    assert '<script type="module" src="/static/app.js">' in page.text and page.headers["cache-control"] == "no-cache"
    for path in ("/static/app.js", "/static/js/shell.js", "/static/style.css"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path
