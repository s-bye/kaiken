"""Telegram initData validation (R-016, D-013)."""
import time

from app.security import check_init_data
from conftest import BOT_TOKEN, OWNER, make_init_data


def test_valid_init_data_gives_the_user():
    user = check_init_data(make_init_data(OWNER), BOT_TOKEN, 3600)
    assert user["id"] == OWNER and user["first_name"] == "Тест"


def test_forged_hash_is_rejected():
    s = make_init_data(OWNER).replace("auth_date=", "auth_date=1")
    assert check_init_data(s, BOT_TOKEN, 10**10) is None


def test_other_bot_token_is_rejected():
    assert check_init_data(make_init_data(OWNER, token="999:OTHER"), BOT_TOKEN, 3600) is None


def test_stale_init_data_is_rejected():
    old = int(time.time()) - 7200
    assert check_init_data(make_init_data(OWNER, auth_date=old), BOT_TOKEN, 3600) is None
    assert check_init_data(make_init_data(OWNER, auth_date=old), BOT_TOKEN, 10800)["id"] == OWNER


def test_extra_fields_are_part_of_the_signature():
    # newer clients add fields such as `signature`; they are covered by the hash like any other field
    s = make_init_data(OWNER, signature="abc", start_param="tx_5")
    assert check_init_data(s, BOT_TOKEN, 3600)["id"] == OWNER
    assert check_init_data(s.replace("tx_5", "tx_6"), BOT_TOKEN, 3600) is None


def test_empty_input():
    assert check_init_data("", BOT_TOKEN, 3600) is None
    assert check_init_data(make_init_data(OWNER), "", 3600) is None
