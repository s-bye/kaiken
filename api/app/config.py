"""Settings: one TOML file + the environment (D-019).

- `config.toml` (path in `TRACKER_CONFIG`, default `<repo>/config.toml`) holds every non-secret setting;
  `config.example.toml` documents each key and its default. Without the file the defaults apply.
- Secrets come only from the environment: `DATABASE_URL`, `TG_TOKEN`, `TRACKER_WEBHOOK_SECRET`,
  `TRACKER_DATA_KEY`.
  A secret-looking key in the TOML is a load error.
- Any key can be overridden by `TRACKER_<SECTION>_<KEY>` (tests, CI); lists as JSON or comma-separated.
- A wrong type or value stops the service with a clear message.
Read settings at call time (`config.settings.telegram.…`), not at import, so tests can change them.
"""
from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path
from typing import Literal, get_args, get_origin
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

NotifyKind = Literal["expense", "income", "transfer", "withdrawal", "unparsed"]
NOTIFY_KINDS: tuple[str, ...] = get_args(NotifyKind)
SECRET_WORDS = ("token", "secret", "password", "database_url", "dsn", "data_key")
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config.toml"


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Server(Section):
    public_url: str = "http://localhost:8000"   # the Mini App and webhook URLs are built from it
    tz_display: str = "Asia/Bishkek"            # day and month boundaries (invariant 6)
    shortcut_max_body: int = Field(32 * 1024, gt=0)

    @field_validator("public_url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return v.rstrip("/")

    @field_validator("tz_display")
    @classmethod
    def _tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except Exception as e:  # ZoneInfoNotFoundError is a KeyError, which pydantic wouldn't report
            raise ValueError(f"unknown time zone {v!r}") from e
        return v


class Database(Section):
    pool_max_size: int = Field(10, ge=1)
    encrypt: bool = False                        # seal amounts, merchants, notes and raw events (D-034)


class Telegram(Section):
    bot_username: str = ""                       # without @; for links in messages
    allowed_user_ids: list[int] = []             # whitelist: only these Telegram users get in (D-013)
    init_data_max_age_sec: int = Field(86400, gt=0)
    notify_default: list[NotifyKind] = ["expense", "unparsed"]   # a user's own setting overrides it (D-022)
    notify_delay_sec: int = Field(30, ge=0)      # lets the Wallet event and the bank push merge first (D-005)
    notify_detail: Literal["full", "short"] = "full"   # bot messages are not end-to-end encrypted (D-018)
    worker_poll_sec: float = Field(2.0, gt=0)
    keepalive_idle_sec: int = Field(120, ge=0)  # reuse a connection to Telegram this long after its last call; 0: off (D-030)


class Parser(Section):
    dedup_window_sec: int = Field(300, ge=0)     # Apple Pay + bank push merge window (D-005)
    transfer_window_sec: int = Field(120, ge=0)  # an outgoing and an incoming transfer this close: own accounts (D-028)
    notice_window_sec: int = Field(60, ge=0)     # a push without an amount this close to an operation: its note (D-028)


class Settings(Section):
    server: Server = Server()
    database: Database = Database()
    telegram: Telegram = Telegram()
    parser: Parser = Parser()


class ConfigError(RuntimeError):
    pass


# Env names used before D-019; kept as overrides during the transition.
LEGACY_ENV = {"TZ_DISPLAY": ("server", "tz_display"), "DEDUP_WINDOW_SEC": ("parser", "dedup_window_sec")}


def _find_secrets(data: dict, path: str = "") -> list[str]:
    found = []
    for k, v in data.items():
        key = f"{path}.{k}" if path else k
        if isinstance(v, dict):
            found += _find_secrets(v, key)
        elif any(w in k.lower() for w in SECRET_WORDS):
            found.append(key)
    return found


def _env_value(raw: str, annotation) -> object:
    try:
        return json.loads(raw)
    except ValueError:
        if get_origin(annotation) is list:
            return [x.strip() for x in raw.split(",") if x.strip()]
        return raw


def load(path: str | os.PathLike | None = None, env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    p = Path(path or env.get("TRACKER_CONFIG") or DEFAULT_PATH)
    data: dict = {}
    if p.is_file():
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{p}: {e}") from e
        if secrets := _find_secrets(data):
            raise ConfigError(f"{p}: secrets belong in the environment, not the config: {', '.join(secrets)}")
    elif env.get("TRACKER_CONFIG"):
        raise ConfigError(f"TRACKER_CONFIG points to a missing file: {p}")

    for name, (section, key) in LEGACY_ENV.items():
        if name in env:
            data.setdefault(section, {})[key] = env[name]
    for section, model in Settings.model_fields.items():
        for key, field in model.annotation.model_fields.items():
            name = f"TRACKER_{section}_{key}".upper()
            if name in env:
                data.setdefault(section, {})[key] = _env_value(env[name], field.annotation)
    try:
        return Settings.model_validate(data)
    except ValidationError as e:
        raise ConfigError(f"{p}: {e}") from e


settings = load()

# Secrets: only from the environment.
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://tracker:tracker@localhost:5432/tracker")


def bot_token() -> str:
    return os.environ.get("TG_TOKEN", "")


def webhook_secret() -> str:
    return os.environ.get("TRACKER_WEBHOOK_SECRET", "")


def data_key() -> str:
    """The master key of app/vault.py. Lost key = lost data: keep a copy away from the server and its backups."""
    key = os.environ.get("TRACKER_DATA_KEY", "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        raise ConfigError("TRACKER_DATA_KEY must be 64 hex digits (openssl rand -hex 32): "
                          "the data is encrypted or database.encrypt is on")
    return key
