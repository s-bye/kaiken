import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from urllib.parse import parse_qsl

from fastapi import HTTPException, Request


def new_token(nbytes: int = 24) -> str:
    # URL-safe alphabet has no '.', so tokens can be joined as '<id>.<secret>' and split unambiguously
    return secrets.token_urlsafe(nbytes)


def sha256(s: str) -> bytes:
    return hashlib.sha256(s.encode()).digest()


def check_sha(s: str, h: bytes | None) -> bool:
    return h is not None and hmac.compare_digest(sha256(s), bytes(h))


def check_init_data(init_data: str, bot_token: str, max_age: int, now: float | None = None) -> dict | None:
    """Telegram Mini App initData (D-013): HMAC-SHA256 over the sorted `key=value` lines without `hash`,
    key = HMAC_SHA256("WebAppData", bot_token). Returns the Telegram user dict, or None if forged or stale."""
    if not init_data or not bot_token:
        return None
    data = dict(parse_qsl(init_data, keep_blank_values=True))
    got = data.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(key, check.encode(), hashlib.sha256).hexdigest(), got):
        return None
    try:
        age = (time.time() if now is None else now) - int(data.get("auth_date", "0"))
        user = json.loads(data.get("user", ""))
    except ValueError:
        return None
    if not 0 <= age <= max_age or not isinstance(user, dict) or not isinstance(user.get("id"), int):
        return None
    return user


def sign(key: str, *parts) -> str:
    """Short HMAC for links that can't carry the Authorization header (CSV download from the Mini App)."""
    msg = "|".join(map(str, parts)).encode()
    return hmac.new(sha256("link:" + key), msg, hashlib.sha256).hexdigest()[:32]


class RateLimiter:
    """Simple in-memory limit: `limit` requests per `window` seconds per key (IP), per worker (D-010)."""

    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, request: Request, scope: str = ""):
        key = f"{scope}:{request.client.host if request.client else '?'}"
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(429, "too many requests")
        q.append(now)
