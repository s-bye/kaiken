-- 006: the bot's "Note" button sends a prompt to reply to; a reply to it becomes the operation's note (R-034, D-032).
-- A row lives from the prompt until the reply. Reversible: drop the table.
create table note_prompts (
    chat_id        bigint not null,
    message_id     bigint not null,
    transaction_id bigint not null references transactions(id) on delete cascade,
    created_at     timestamptz not null default now(),
    primary key (chat_id, message_id)
);
