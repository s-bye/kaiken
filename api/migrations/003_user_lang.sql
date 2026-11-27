-- 003: the user's language for the Mini App and bot messages (D-025). Reversible: drop the column.
-- No check constraint: the language list lives in static/i18n/index.json, so adding a language needs no migration.
alter table users add column lang text;
