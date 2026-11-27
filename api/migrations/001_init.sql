-- Expense tracker: base schema
-- raw_events — immutable journal of everything the shortcuts sent (source for reparse)
-- transactions — parsed operations, one per raw_event (wallet+push duplicates are marked duplicate)

create table users (
    id            bigserial primary key,
    login         text not null unique,
    password_hash text not null,
    created_at    timestamptz not null default now()
);

create table sessions (
    token_hash bytea primary key,
    user_id    bigint not null references users(id) on delete cascade,
    created_at timestamptz not null default now(),
    expires_at timestamptz not null
);
create index on sessions (expires_at);

create table devices (
    id               text primary key check (id ~ '^[A-Za-z0-9_-]{16,64}$'),
    secret_hash      bytea not null,
    user_id          bigint references users(id) on delete set null,
    kinds            text[] not null default '{}',      -- bank / wallet: which shortcuts registered
    name             text,
    pair_code_hash   bytea,
    pair_expires_at  timestamptz,
    shortcut_version text,
    created_at       timestamptz not null default now(),
    last_seen_at     timestamptz
);
create index on devices (user_id);

create table raw_events (
    id               bigserial primary key,
    device_id        text not null references devices(id) on delete cascade,
    event_id         text not null,
    source           text not null check (source in ('push', 'wallet', 'manual')),
    occurred_at      timestamptz not null,
    received_at      timestamptz not null default now(),
    shortcut_version text,
    payload          jsonb not null,
    unique (device_id, event_id)
);
create index on raw_events (device_id, occurred_at);

create table categories (
    id       bigserial primary key,
    user_id  bigint references users(id) on delete cascade,   -- null = shared
    name     text not null,
    emoji    text,
    color    text,
    sort     int not null default 100
);
create unique index on categories (coalesce(user_id, 0), lower(name));

-- Categorization rules: substring (lower) in merchant/text -> category. user_id null = defaults.
create table merchant_rules (
    id          bigserial primary key,
    user_id     bigint references users(id) on delete cascade,
    pattern     text not null,
    category_id bigint not null references categories(id) on delete cascade,
    priority    int not null default 100,     -- lower = stronger; personal 10, defaults 100
    created_at  timestamptz not null default now()
);
create unique index on merchant_rules (coalesce(user_id, 0), pattern);

create table transactions (
    id             bigserial primary key,
    raw_event_id   bigint unique references raw_events(id) on delete cascade,  -- null for manual entries
    device_id      text references devices(id) on delete set null,
    user_id        bigint references users(id) on delete cascade,              -- null until the device is paired
    source         text not null,
    occurred_at    timestamptz not null,
    bank           text,
    card           text,
    direction      text check (direction in ('out', 'in')),
    kind           text check (kind in ('purchase', 'payment', 'transfer', 'withdrawal', 'topup', 'refund', 'fee', 'other')),
    amount         numeric(14, 2),
    currency       char(3),
    merchant       text,
    balance        numeric(14, 2),
    category_id    bigint references categories(id) on delete set null,
    category_manual boolean not null default false,  -- category set by a human — reparse keeps it
    status         text not null check (status in ('parsed', 'unparsed', 'ignored', 'duplicate')),
    duplicate_of   bigint references transactions(id) on delete set null,
    parser_version int not null default 0,
    note           text,
    edited         boolean not null default false,   -- fields edited by hand — reparse skips the row
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);
create index on transactions (user_id, occurred_at);
create index on transactions (device_id, occurred_at);
create index on transactions (status);

-- Default categories (names are user-facing data)
insert into categories (name, emoji, color, sort) values
    ('Продукты',          '🛒', '#4caf50', 10),
    ('Кафе и рестораны',  '🍽', '#ff9800', 20),
    ('Доставка еды',      '🛵', '#ff5722', 25),
    ('Транспорт и такси', '🚕', '#ffc107', 30),
    ('Топливо',           '⛽', '#795548', 35),
    ('Связь и интернет',  '📱', '#03a9f4', 40),
    ('Коммуналка',        '💡', '#607d8b', 45),
    ('Здоровье и аптеки', '💊', '#e91e63', 50),
    ('Маркетплейсы',      '📦', '#9c27b0', 55),
    ('Одежда',            '👕', '#673ab7', 60),
    ('Развлечения',       '🎮', '#3f51b5', 65),
    ('Подписки',          '🔁', '#00bcd4', 70),
    ('Переводы',          '↔️', '#9e9e9e', 80),
    ('Снятие наличных',   '💵', '#8bc34a', 85),
    ('Комиссии',          '🧾', '#f44336', 90),
    ('Прочее',            '•',  '#bdbdbd', 99);

insert into merchant_rules (pattern, category_id)
select p, (select id from categories where user_id is null and name = c)
from (values
    ('globus', 'Продукты'), ('глобус', 'Продукты'), ('народный', 'Продукты'), ('narodnyi', 'Продукты'),
    ('фрунзе', 'Продукты'), ('frunze', 'Продукты'), ('spar', 'Продукты'), ('супермаркет', 'Продукты'),
    ('supermarket', 'Продукты'), ('market', 'Продукты'), ('маркет', 'Продукты'),
    ('кафе', 'Кафе и рестораны'), ('cafe', 'Кафе и рестораны'), ('coffee', 'Кафе и рестораны'),
    ('кофе', 'Кафе и рестораны'), ('ресторан', 'Кафе и рестораны'), ('restaurant', 'Кафе и рестораны'),
    ('kfc', 'Кафе и рестораны'), ('burger', 'Кафе и рестораны'), ('pizza', 'Кафе и рестораны'),
    ('пицц', 'Кафе и рестораны'), ('navat', 'Кафе и рестораны'), ('нават', 'Кафе и рестораны'),
    ('glovo', 'Доставка еды'), ('namba food', 'Доставка еды'), ('yandex eda', 'Доставка еды'),
    ('яндекс еда', 'Доставка еды'),
    ('yandex go', 'Транспорт и такси'), ('yandex.taxi', 'Транспорт и такси'), ('яндекс go', 'Транспорт и такси'),
    ('indrive', 'Транспорт и такси'), ('indriver', 'Транспорт и такси'), ('такси', 'Транспорт и такси'),
    ('taxi', 'Транспорт и такси'), ('tulpar', 'Транспорт и такси'),
    ('азс', 'Топливо'), ('gazprom', 'Топливо'), ('газпром', 'Топливо'), ('petrol', 'Топливо'),
    ('megacom', 'Связь и интернет'), ('мегаком', 'Связь и интернет'), ('beeline', 'Связь и интернет'),
    ('билайн', 'Связь и интернет'), ('nurtelecom', 'Связь и интернет'), ('saima', 'Связь и интернет'),
    ('кыргызтелеком', 'Связь и интернет'), ('kyrgyztelecom', 'Связь и интернет'),
    ('электр', 'Коммуналка'), ('газ ', 'Коммуналка'), ('водоканал', 'Коммуналка'), ('тазалык', 'Коммуналка'),
    ('аптек', 'Здоровье и аптеки'), ('pharm', 'Здоровье и аптеки'), ('неман', 'Здоровье и аптеки'),
    ('клиник', 'Здоровье и аптеки'), ('clinic', 'Здоровье и аптеки'),
    ('wildberries', 'Маркетплейсы'), ('ozon', 'Маркетплейсы'), ('aliexpress', 'Маркетплейсы'),
    ('temu', 'Маркетплейсы'), ('lalafo', 'Маркетплейсы'),
    ('steam', 'Развлечения'), ('playstation', 'Развлечения'), ('кино', 'Развлечения'), ('cinema', 'Развлечения'),
    ('netflix', 'Подписки'), ('spotify', 'Подписки'), ('apple.com', 'Подписки'), ('itunes', 'Подписки'),
    ('youtube', 'Подписки'), ('openai', 'Подписки'), ('anthropic', 'Подписки'), ('claude.ai', 'Подписки')
) as v(p, c);
