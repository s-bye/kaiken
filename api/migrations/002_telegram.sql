-- 002: Telegram instead of login/password (D-013), bot notifications through an outbox (D-018, D-022).
-- Not reversible: password hashes and sessions are dropped.

-- users: identified by the Telegram id; login stays as a legacy name for linking existing users (cli link-telegram)
alter table users add column telegram_user_id bigint unique;
alter table users alter column login drop not null;
alter table users drop column password_hash;
drop table sessions;

-- which operations the bot sends; null = telegram.notify_default from the config (D-022)
alter table users add column notify text[]
    check (notify <@ array['expense', 'income', 'transfer', 'withdrawal', 'unparsed']::text[]);

-- review in the bot chat (D-022)
alter table transactions add column confirmed_at  timestamptz;   -- "Accept" in the chat or the Mini App
alter table transactions add column tg_chat_id    bigint;        -- the bot message about this operation
alter table transactions add column tg_message_id bigint;

-- Jobs for the bot worker (D-018). No FK to transactions: a "deleted" job outlives its row.
create table outbox (
    id             bigserial primary key,
    kind           text not null check (kind in ('tx_new', 'tx_sync', 'tx_deleted')),
    transaction_id bigint,
    payload        jsonb not null default '{}',
    not_before     timestamptz not null default now(),
    attempts       int not null default 0,
    last_error     text,
    created_at     timestamptz not null default now(),
    done_at        timestamptz
);
create index on outbox (not_before) where done_at is null;
