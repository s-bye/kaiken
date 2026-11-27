-- 004: stable codes for the default categories, so their names come from the language dictionaries (D-026).
-- The user's own categories have no code and keep the name they were given. Reversible: drop the column.
alter table categories add column code text;
update categories c set code = v.code
from (values
    ('Продукты', 'groceries'), ('Кафе и рестораны', 'cafes'), ('Доставка еды', 'food_delivery'),
    ('Транспорт и такси', 'transport'), ('Топливо', 'fuel'), ('Связь и интернет', 'mobile_internet'),
    ('Коммуналка', 'utilities'), ('Здоровье и аптеки', 'health'), ('Маркетплейсы', 'marketplaces'),
    ('Одежда', 'clothing'), ('Развлечения', 'entertainment'), ('Подписки', 'subscriptions'),
    ('Переводы', 'transfers'), ('Снятие наличных', 'cash'), ('Комиссии', 'fees'), ('Прочее', 'other')
) as v(name, code)
where c.user_id is null and c.name = v.name;
create unique index categories_code_key on categories (code) where code is not null;
