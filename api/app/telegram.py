"""Minimal Telegram Bot API client on the stdlib (no runtime dependency).

Never called on the event ingestion path (invariant 7): the bot worker and the webhook use it.
Tests replace `call` with a recorder.

IPv4 only: from the VPS, connecting to api.telegram.org over IPv6 sometimes hangs for the whole timeout (seen
2026-11-24: 1 in 5 connections, 10 s each, while IPv4 answers in 0.1 s). Python tries IPv6 first, and a webhook
blocked that long holds every later update of the bot.

Keep-alive (D-030): a call reuses an open HTTPS connection to Telegram instead of a new TCP + TLS handshake, while
the bot is busy. A connection unused for `telegram.keepalive_idle_sec` is closed; 0 opens one per call. The
connections are the bot's, shared by all users: busy hours reuse them, quiet ones close them.
"""
from __future__ import annotations

import http.client
import json
import logging
import socket
import ssl
import threading
import time

from . import config

log = logging.getLogger("tracker.telegram")
HOST = "api.telegram.org"
POOL_MAX = 4                    # idle connections kept; the webhook runs calls in parallel threads


def connect_ipv4(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **kw):
    """`socket.create_connection`, but only over the host's IPv4 addresses."""
    host, port = address
    last: OSError | None = None
    for *_, sockaddr in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
        try:
            return socket.create_connection(sockaddr, timeout, source_address)
        except OSError as e:
            last = e
    raise last or OSError(f"no IPv4 address for {host}")


class IPv4HTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = connect_ipv4


class Pool:
    """Idle keep-alive connections to Telegram, newest last. Safe across threads."""

    def __init__(self):
        self.lock = threading.Lock()
        self.idle: list[tuple[IPv4HTTPSConnection, float]] = []
        self.context = ssl.create_default_context()
        self.reaper: threading.Thread | None = None

    def get(self, timeout: float) -> tuple[IPv4HTTPSConnection, bool]:
        """A connection and whether it was used before (a reused one may have been closed by Telegram)."""
        self.prune()
        with self.lock:
            item = self.idle.pop() if self.idle else None
        if item:
            conn = item[0]
            conn.timeout = timeout
            if conn.sock:
                conn.sock.settimeout(timeout)
            return conn, True
        return IPv4HTTPSConnection(HOST, timeout=timeout, context=self.context), False

    def put(self, conn: IPv4HTTPSConnection) -> None:
        if config.settings.telegram.keepalive_idle_sec <= 0:
            conn.close()
            return
        with self.lock:
            self.idle.append((conn, time.monotonic()))
            extra = self.idle[:-POOL_MAX]
            del self.idle[:-POOL_MAX]
            if self.reaper is None:
                self.reaper = threading.Thread(target=self.reap, name="telegram-keepalive", daemon=True)
                self.reaper.start()
        for c, _ in extra:
            c.close()

    def prune(self) -> None:
        """Close the connections idle longer than the setting (all of them when keep-alive is off)."""
        limit = config.settings.telegram.keepalive_idle_sec
        now = time.monotonic()
        with self.lock:
            old = [c for c, t in self.idle if now - t >= limit]
            self.idle = [(c, t) for c, t in self.idle if now - t < limit]
        for c in old:
            c.close()

    def reap(self) -> None:
        """Closes idle connections in a quiet time too, not only at the next call."""
        while True:
            time.sleep(min(max(config.settings.telegram.keepalive_idle_sec / 2, 5), 60))
            self.prune()

    def clear(self) -> None:
        with self.lock:
            idle, self.idle = self.idle, []
        for c, _ in idle:
            c.close()


pool = Pool()
# a reused connection that Telegram already closed fails like this before the request is read: send it again
STALE = (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError, ConnectionAbortedError)


class TelegramError(RuntimeError):
    def __init__(self, description: str, code: int | None = None, retry_after: int | None = None):
        super().__init__(description)
        self.code, self.retry_after = code, retry_after

    @property
    def not_modified(self) -> bool:
        return "message is not modified" in str(self)

    @property
    def gone(self) -> bool:
        """The message can't be edited any more (deleted, too old) — not worth retrying."""
        s = str(self).lower()
        return self.code == 400 and ("message to edit not found" in s or "message can't be edited" in s)


def request(path: str, data: bytes, timeout: float) -> tuple[int, bytes, bool]:
    """POST over a pooled connection: (status, body, whether the connection was new)."""
    keep = config.settings.telegram.keepalive_idle_sec > 0
    for attempt in (1, 2):
        conn, reused = pool.get(timeout)
        try:
            conn.request("POST", path, body=data, headers={"Content-Type": "application/json",
                                                          "Connection": "keep-alive" if keep else "close"})
            r = conn.getresponse()
            body = r.read()
        except STALE:
            conn.close()
            if reused and attempt == 1:
                continue
            raise
        except BaseException:
            conn.close()
            raise
        if r.will_close:
            conn.close()
        else:
            pool.put(conn)
        return r.status, body, not reused
    raise AssertionError("unreachable")


def call(method: str, timeout: float = 10, **params) -> dict:
    token = config.bot_token()
    if not token:
        raise TelegramError("TG_TOKEN is not set")
    started, fresh = time.monotonic(), True
    try:
        status, raw, fresh = request(f"/bot{token}/{method}", json.dumps(params).encode(), timeout)
    except (http.client.HTTPException, OSError) as e:      # TimeoutError and ssl errors are OSError
        raise TelegramError(f"network: {e}") from e
    finally:
        # the method and the time only: never the parameters (message texts) or the URL (it holds the token)
        log.info("%s %.0f ms%s", method, (time.monotonic() - started) * 1000, " new connection" if fresh else "")
    try:
        body = json.loads(raw)
    except ValueError:
        raise TelegramError(f"HTTP {status}", status) from None
    if not body.get("ok"):
        raise TelegramError(body.get("description", "error"), body.get("error_code"),
                            (body.get("parameters") or {}).get("retry_after"))
    return body["result"]
