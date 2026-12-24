"""Admin commands. Run from api/ with the service's environment, e.g. on the server:

  sudo systemd-run --pty --wait --collect -p User=tracker -p EnvironmentFile=/etc/tracker/env \\
    -p WorkingDirectory=/opt/tracker/api /opt/tracker/venv/bin/python -m app.cli <command> ...

  link-telegram <login> <telegram_id>   attach an existing (pre-Telegram) user to a Telegram account
  reparse <telegram_id>                 reparse the user's transactions after a rules change
  reseal                                bring stored data to database.encrypt: encrypt all of it, or decrypt it back
                                        (stop tracker and tracker-bot and make a backup first)
  tg-setup                              register the webhook, the menu button and the /start command with Telegram
  tg-info                               show what Telegram knows about the webhook
"""
import sys

from . import config, i18n, telegram, vault
from .db import migrate, pool
from .services import reparse


def link_telegram(c, login: str, tg_id: str):
    tg = int(tg_id)
    if c.execute("select 1 from users where telegram_user_id = %s", (tg,)).fetchone():
        sys.exit("этот Telegram ID уже привязан к пользователю")
    if c.execute("update users set telegram_user_id = %s where login = %s", (tg, login.strip().lower())).rowcount == 0:
        sys.exit("нет такого пользователя")
    if tg not in config.settings.telegram.allowed_user_ids:
        print(f"внимание: {tg} нет в telegram.allowed_user_ids — добавьте его в config.toml")


def do_reparse(c, tg_id: str):
    u = c.execute("select id from users where telegram_user_id = %s", (int(tg_id),)).fetchone()
    if not u:
        sys.exit("нет пользователя с таким Telegram ID")
    print(reparse(c, u["id"]))


def do_reseal(c):
    n = vault.reseal(c)
    c.commit()
    c.autocommit = True
    vault.scrub(c)
    c.autocommit = False
    print("encrypted:" if vault.enabled() else "decrypted:", n)


def tg_setup():
    url = config.settings.server.public_url
    secret = config.webhook_secret()
    if not url.startswith("https://"):
        sys.exit("server.public_url must be https:// for the webhook and the Mini App")
    if not secret:
        sys.exit("TRACKER_WEBHOOK_SECRET is not set")
    telegram.call("setWebhook", url=f"{url}/tg/webhook", secret_token=secret,
                  allowed_updates=["message", "callback_query"], drop_pending_updates=False)
    default = i18n.default()
    telegram.call("setChatMenuButton", menu_button={"type": "web_app", "text": i18n.t(default, "bot.menu"),
                                                    "web_app": {"url": url + "/"}})
    # the command descriptions in every language Telegram users may have; the default for the rest
    def commands(lang: str) -> list[dict]:
        return [{"command": "start", "description": i18n.t(lang, "bot.cmdStart")},
                {"command": "today", "description": i18n.t(lang, "bot.cmdToday")},
                {"command": "week", "description": i18n.t(lang, "bot.cmdWeek")},
                {"command": "month", "description": i18n.t(lang, "bot.cmdMonth")},
                {"command": "help", "description": i18n.t(lang, "bot.cmdHelp")}]
    telegram.call("setMyCommands", commands=commands(default))
    for code in i18n.codes():
        telegram.call("setMyCommands", language_code=code, commands=commands(code))
    me = telegram.call("getMe")
    print(f"ok: @{me.get('username')} → {url}/tg/webhook")
    if config.settings.telegram.bot_username and config.settings.telegram.bot_username != me.get("username"):
        print(f"внимание: telegram.bot_username = {config.settings.telegram.bot_username}, а бот — {me.get('username')}")


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else ""
    if cmd == "tg-setup" and len(args) == 1:
        return tg_setup()
    if cmd == "tg-info" and len(args) == 1:
        info = telegram.call("getWebhookInfo")
        return print({k: info.get(k) for k in ("url", "pending_update_count", "last_error_date", "last_error_message")})
    db_cmds = {"link-telegram": (link_telegram, 3), "reparse": (do_reparse, 2), "reseal": (do_reseal, 1)}
    if cmd not in db_cmds or len(args) != db_cmds[cmd][1]:
        sys.exit(__doc__)
    pool.open(wait=True)
    try:
        migrate()
        with pool.connection() as c:
            vault.check(c)
            c.commit()
            db_cmds[cmd][0](c, *args[1:])
            c.commit()
    finally:
        pool.close()
    print("ok")


if __name__ == "__main__":
    main()
