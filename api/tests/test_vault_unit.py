"""Sealing values (R-036, D-034): no database."""
from decimal import Decimal

import pytest

from app import config, vault


@pytest.fixture
def sealed(monkeypatch):
    monkeypatch.setattr(config.settings.database, "encrypt", True)


def test_a_value_comes_back_and_is_not_readable():
    blob = vault.seal("raw_events", 7, {"push": {"body": "Покупка 450,00 KGS Globus"}})
    assert vault.unseal("raw_events", blob) == {"push": {"body": "Покупка 450,00 KGS Globus"}}
    assert b"Globus" not in blob and "Покупка".encode() not in blob
    assert vault.seal("raw_events", 7, "x") != vault.seal("raw_events", 7, "x")      # equal values look different


def test_the_length_does_not_tell_the_merchant():
    assert len(vault.seal("transactions", 1, "KFC")) == len(vault.seal("transactions", 1, "Globus Market"))


def test_another_key_place_user_or_a_changed_blob_does_not_open(monkeypatch):
    blob = vault.seal("transactions", 1, "x")
    other_user = blob[:1] + (2).to_bytes(8, "big") + blob[9:]
    for table, bad in (("raw_events", blob), ("transactions", other_user), ("transactions", blob[:-1] + bytes([blob[-1] ^ 1]))):
        with pytest.raises(config.ConfigError, match="does not open"):
            vault.unseal(table, bad)
    monkeypatch.setenv("TRACKER_DATA_KEY", "ab" * 32)
    with pytest.raises(config.ConfigError, match="does not open"):
        vault.unseal("transactions", blob)


@pytest.mark.parametrize("key", ["", "abc", "zz" * 32])
def test_a_missing_or_bad_key_is_refused_without_showing_it(monkeypatch, key):
    monkeypatch.setenv("TRACKER_DATA_KEY", key)
    with pytest.raises(config.ConfigError) as e:
        vault.seal("transactions", 1, "x")
    assert not key or key not in str(e.value)


def test_transaction_columns(sealed):
    cols = vault.tx_columns(1, {"amount": Decimal("450.005"), "merchant": "Globus", "bank": "MBANK"})
    assert [cols[f] for f in vault.FIELDS] == [None] * 5 and cols["enc"]
    row = vault.open_tx({"id": 3, **cols})
    assert row == {"id": 3, "amount": Decimal("450.01"), "balance": None, "merchant": "Globus", "card": None, "note": None}
    with pytest.raises(ValueError, match="amount"):
        vault.tx_columns(1, {"amount": Decimal(10) ** 12})


def test_plain_when_the_setting_is_off():
    cols = vault.tx_columns(1, {"merchant": "Globus"})
    assert cols["merchant"] == "Globus" and cols["enc"] is None
    assert vault.rule_columns(1, "globus") == {"pattern": "globus", "enc": None}


def test_a_rule_hash_is_stable_per_user(sealed):
    a, b, other = vault.rule_columns(1, "globus"), vault.rule_columns(1, "globus"), vault.rule_columns(2, "globus")
    assert a["pattern"] == b["pattern"] != other["pattern"] and "globus" not in a["pattern"]
    assert vault.open_rule(a)["pattern"] == "globus"


def test_the_access_log_has_no_query():
    import logging
    from app.main import NoQuery
    r = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d',
                          ("127.0.0.1", "GET", "/api/transactions?q=Globus", "1.1", 200), None)
    assert NoQuery().filter(r) and r.getMessage() == '127.0.0.1 - "GET /api/transactions HTTP/1.1" 200'
