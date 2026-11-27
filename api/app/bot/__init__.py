"""Telegram bot (R-014, D-013, D-022).

webhook.py    POST /tg/webhook: the secret check, the timing log, routing an update to a handler
common.py     whitelist, the user's language and row, the "no access" reply, the Mini App button
commands.py   /start, /help, /today /week /month and the period buttons (R-032)
entry.py      an expense typed as one line → a manual operation (R-031)
callbacks.py  the buttons under operation messages: accept, category, reject (D-022)
manual.py     the one-line parser and category matching (pure)
digest.py     the summary text and its period windows

The router is imported from `webhook` directly (`app.main`), so importing the pure modules needs no database.
"""
