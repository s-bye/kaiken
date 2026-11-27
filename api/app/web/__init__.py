"""JSON API for the Telegram Mini App (D-012, D-013), under `/api`.

Every request carries `Authorization: tma <initData>` (`auth.py`); only whitelisted Telegram users get in, and their
user row is created on the first request. Bot messages are updated through the outbox (D-022), never inline.
"""
from fastapi import APIRouter

from . import categories, devices, export, settings, summary, transactions

router = APIRouter(prefix="/api")
for module in (settings, devices, categories, summary, transactions, export):
    router.include_router(module.router)
