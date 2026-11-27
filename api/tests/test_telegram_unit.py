"""Bot API client: IPv4 only (IPv6 to api.telegram.org can hang for the whole timeout from the VPS)."""
import socket

import pytest

from app import telegram


def test_connects_over_ipv4_only(monkeypatch):
    asked, made = [], []
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, family=0, type=0, *a: asked.append(family) or
                        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("149.154.166.110", port))])
    monkeypatch.setattr(socket, "create_connection", lambda addr, timeout=None, source=None: made.append(addr) or "sock")
    assert telegram.connect_ipv4(("api.telegram.org", 443), 5) == "sock"
    assert asked == [socket.AF_INET] and made == [("149.154.166.110", 443)]


def test_tries_the_next_ipv4_address(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 443)),
                                                                  (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.2", 443))])

    def create(addr, timeout=None, source=None):
        if addr[0] == "10.0.0.1":
            raise TimeoutError("timed out")
        return "sock"
    monkeypatch.setattr(socket, "create_connection", create)
    assert telegram.connect_ipv4(("api.telegram.org", 443), 5) == "sock"
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    with pytest.raises(OSError):
        telegram.connect_ipv4(("api.telegram.org", 443), 5)


def test_the_client_uses_the_ipv4_connection():
    conn, reused = telegram.Pool().get(5)
    assert isinstance(conn, telegram.IPv4HTTPSConnection) and not reused
    assert conn._create_connection is telegram.connect_ipv4
