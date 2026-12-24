-- 007: room for encrypted values (R-036, D-034). Nothing is encrypted here: `database.encrypt` turns it on for new
-- rows, `python -m app.cli reseal` converts the old ones. `enc` holds what the plain columns would, sealed by
-- app/vault.py; a row is either plain or sealed, never both.
-- Reversible while nothing is sealed (run `reseal` with encrypt = false first): drop the constraints and the `enc`
-- columns, then `alter table raw_events alter column payload set not null`.
alter table transactions add column enc bytea;
alter table transactions add constraint transactions_plain_or_enc check (
    enc is null or (amount is null and balance is null and merchant is null and card is null and note is null));

alter table raw_events add column enc bytea;
alter table raw_events alter column payload drop not null;
alter table raw_events add constraint raw_events_plain_or_enc check ((payload is null) <> (enc is null));

-- a sealed rule keeps a keyed hash in `pattern`, so the unique index still finds the same merchant
alter table merchant_rules add column enc bytea;
