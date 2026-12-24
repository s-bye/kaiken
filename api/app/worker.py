"""Bot worker (D-018): sends and updates bot messages from the outbox. Runs as `python -m app.worker`
(systemd `tracker-bot.service`), separately from the API, so Telegram never slows down event ingestion."""
from __future__ import annotations

import logging
import signal
import threading

from . import config, vault
from .db import migrate, pool
from .notify import process_once

log = logging.getLogger("tracker.worker")
stop = threading.Event()


def run():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    if not config.bot_token():
        log.warning("TG_TOKEN is not set: jobs will wait and retry")
    pool.open(wait=True)
    migrate()
    with pool.connection() as c:
        vault.check(c)
    log.info("bot worker started")
    try:
        while not stop.is_set():
            try:
                with pool.connection() as c:
                    busy = process_once(c)
            except Exception:
                log.exception("worker step failed")
                busy = False
            if not busy:
                stop.wait(config.settings.telegram.worker_poll_sec)
    finally:
        pool.close()
        log.info("bot worker stopped")


if __name__ == "__main__":
    run()
