-- 005: a transfer between the owner's own accounts is two rows, the outgoing and the incoming one, linked to each
-- other (D-028). Neither counts as spending or income. Reversible: drop the column.
alter table transactions add column pair_id bigint references transactions(id) on delete set null;
create index transactions_pair_id_idx on transactions (pair_id) where pair_id is not null;
