"""Bot API keep-alive (D-030): connections are reused, closed when idle or switched off, a stale one is retried."""
import http.client

import pytest

from app import config, telegram


class FakeResp:
    def __init__(self, status=200, body=b'{"ok": true, "result": 1}', will_close=False):
        self.status, self._body, self.will_close = status, body, will_close

    def read(self):
        return self._body


class FakeConn:
    made: list["FakeConn"] = []
    fail_next: list[BaseException] = []     # raised by the next getresponse on a reused connection
    respond = FakeResp

    def __init__(self, host, timeout=None, context=None):
        self.host, self.timeout, self.sock = host, timeout, None
        self.requests, self.closed = [], False
        FakeConn.made.append(self)

    def request(self, method, path, body=None, headers=None):
        assert not self.closed
        self.requests.append((method, path, headers))

    def getresponse(self):
        if len(self.requests) > 1 and FakeConn.fail_next:
            raise FakeConn.fail_next.pop()
        return FakeConn.respond()

    def close(self):
        self.closed = True


@pytest.fixture
def fake(monkeypatch):
    FakeConn.made, FakeConn.fail_next, FakeConn.respond = [], [], FakeResp
    monkeypatch.setattr(telegram, "IPv4HTTPSConnection", FakeConn)
    monkeypatch.setenv("TG_TOKEN", "123:abc")
    monkeypatch.setattr(telegram, "pool", telegram.Pool())
    monkeypatch.setattr(telegram.Pool, "reap", lambda self: None)    # no background thread in tests
    yield FakeConn
    telegram.pool.clear()


def test_calls_reuse_one_connection(fake, monkeypatch):
    monkeypatch.setattr(config.settings.telegram, "keepalive_idle_sec", 120)
    for _ in range(3):
        assert telegram.call("getMe") == 1
    assert len(fake.made) == 1 and len(fake.made[0].requests) == 3
    assert fake.made[0].requests[0][2]["Connection"] == "keep-alive"


def test_zero_opens_a_connection_per_call(fake, monkeypatch):
    monkeypatch.setattr(config.settings.telegram, "keepalive_idle_sec", 0)
    telegram.call("getMe"); telegram.call("getMe")
    assert len(fake.made) == 2 and all(c.closed for c in fake.made)
    assert fake.made[0].requests[0][2]["Connection"] == "close"


def test_an_idle_connection_is_closed_and_replaced(fake, monkeypatch):
    monkeypatch.setattr(config.settings.telegram, "keepalive_idle_sec", 60)
    now = [1000.0]
    monkeypatch.setattr(telegram.time, "monotonic", lambda: now[0])
    telegram.call("getMe")
    now[0] += 61
    telegram.pool.prune()                       # what the background reaper does
    assert fake.made[0].closed
    telegram.call("getMe")
    assert len(fake.made) == 2 and not fake.made[1].closed


def test_a_connection_telegram_closed_is_retried_on_a_new_one(fake, monkeypatch):
    monkeypatch.setattr(config.settings.telegram, "keepalive_idle_sec", 120)
    telegram.call("getMe")
    fake.fail_next.append(http.client.RemoteDisconnected("closed"))
    assert telegram.call("sendMessage", chat_id=1, text="x") == 1
    assert len(fake.made) == 2 and fake.made[0].closed


def test_a_fresh_connection_failing_is_an_error_not_a_retry(fake, monkeypatch):
    monkeypatch.setattr(config.settings.telegram, "keepalive_idle_sec", 120)

    class Boom(FakeConn):
        def getresponse(self):
            raise ConnectionResetError("reset")
    monkeypatch.setattr(telegram, "IPv4HTTPSConnection", Boom)
    with pytest.raises(telegram.TelegramError, match="network"):
        telegram.call("getMe")
    assert len(fake.made) == 1


def test_errors_from_telegram_keep_their_description(fake, monkeypatch):
    monkeypatch.setattr(config.settings.telegram, "keepalive_idle_sec", 120)
    fake.respond = lambda: FakeResp(400, b'{"ok": false, "error_code": 400, "description": "Bad Request: chat not found"}')
    with pytest.raises(telegram.TelegramError, match="chat not found") as e:
        telegram.call("sendMessage", chat_id=1, text="x")
    assert e.value.code == 400
    fake.respond = lambda: FakeResp(502, b"<html>bad gateway</html>", will_close=True)
    with pytest.raises(telegram.TelegramError, match="HTTP 502"):
        telegram.call("getMe")
