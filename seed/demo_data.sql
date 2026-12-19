-- demo_data.sql
-- Демонстраційні дані: каталог, читачі та історія видач за останній рік.
--
-- Скрипт розрахований на порожню базу після міграцій. Він не містить
-- BEGIN/COMMIT, бо виконується всередині транзакції (python -m library.migrate --seed).
-- Для запуску вручну, наприклад у DBeaver, виконайте його як скрипт (Alt+X).
--
-- Видачі генеруються процедурно, але детерміновано (setseed), тому при кожному
-- запуску виходить однаковий набір. Дати рахуються від поточного дня, щоб у
-- базі завжди були і повернені, і поточні, і прострочені видачі.

-- Допоміжна функція для генерації коректних ISBN-13 (з контрольною цифрою).
-- Створюється в pg_temp і зникає після закриття з'єднання.
CREATE FUNCTION pg_temp.make_isbn(n integer) RETURNS char(13)
LANGUAGE sql IMMUTABLE AS $$
    WITH digits AS (
        SELECT '978617' || lpad(n::text, 6, '0') AS d
    )
    SELECT (d || ((10 - (
        SELECT sum(substr(d, i, 1)::int * CASE WHEN i % 2 = 0 THEN 3 ELSE 1 END)
        FROM generate_series(1, 12) AS i
    ) % 10) % 10)::text)::char(13)
    FROM digits
$$;

-- ---------------------------------------------------------------------------
-- Довідники каталогу
-- ---------------------------------------------------------------------------

INSERT INTO genres (name) VALUES
    ('Роман'), ('Поезія'), ('Драма'), ('Фантастика'), ('Детектив'),
    ('Історія'), ('Наукова література'), ('Дитяча література'), ('Філософія'), ('Психологія');

INSERT INTO publishers (name, city) VALUES
    ('Видавництво Старого Лева', 'Львів'),
    ('А-ба-ба-га-ла-ма-га', 'Київ'),
    ('Фоліо', 'Харків'),
    ('Наш формат', 'Київ'),
    ('Віхола', 'Київ'),
    ('Клуб Сімейного Дозвілля', 'Харків');

INSERT INTO authors (first_name, last_name, birth_year, country) VALUES
    ('Тарас', 'Шевченко', 1814, 'Україна'),
    ('Іван', 'Франко', 1856, 'Україна'),
    ('Леся', 'Українка', 1871, 'Україна'),
    ('Михайло', 'Коцюбинський', 1864, 'Україна'),
    ('Ольга', 'Кобилянська', 1863, 'Україна'),
    ('Валер''ян', 'Підмогильний', 1901, 'Україна'),
    ('Микола', 'Хвильовий', 1893, 'Україна'),
    ('Сергій', 'Жадан', 1974, 'Україна'),
    ('Юрій', 'Андрухович', 1960, 'Україна'),
    ('Оксана', 'Забужко', 1960, 'Україна'),
    ('Марія', 'Матіос', 1959, 'Україна'),
    ('Андрій', 'Курков', 1961, 'Україна'),
    ('Василь', 'Шкляр', 1951, 'Україна'),
    ('Ліна', 'Костенко', 1930, 'Україна'),
    ('Іван', 'Багряний', 1906, 'Україна'),
    ('Всеволод', 'Нестайко', 1930, 'Україна'),
    ('Джордж', 'Орвелл', 1903, 'Велика Британія'),
    ('Рей', 'Бредбері', 1920, 'США'),
    ('Агата', 'Крісті', 1890, 'Велика Британія'),
    ('Артур', 'Конан Дойл', 1859, 'Велика Британія'),
    ('Юваль Ной', 'Харарі', 1976, 'Ізраїль'),
    ('Стівен', 'Гокінг', 1942, 'Велика Британія'),
    ('Антуан', 'де Сент-Екзюпері', 1900, 'Франція'),
    ('Віктор', 'Франкл', 1905, 'Австрія'),
    ('Альбер', 'Камю', 1913, 'Франція');

-- ---------------------------------------------------------------------------
-- Книги. Дані про видання (рік, видавництво, кількість сторінок) умовні.
-- Колонка popularity не зберігається в базі: вона лише задає, наскільки
-- часто книгу братимуть у симуляції видач нижче.
-- ---------------------------------------------------------------------------

CREATE TEMP TABLE seed_books (
    n           integer,
    title       text,
    year        smallint,
    pages       smallint,
    publisher   text,
    authors     text[],
    genres      text[],
    popularity  numeric
);

INSERT INTO seed_books VALUES
    ( 1, 'Кобзар', 2019, 704, 'Фоліо', '{Шевченко}', '{Поезія}', 3),
    ( 2, 'Захар Беркут', 2018, 256, 'Фоліо', '{Франко}', '{Роман,Історія}', 2),
    ( 3, 'Лісова пісня', 2020, 192, 'А-ба-ба-га-ла-ма-га', '{Українка}', '{Драма,Поезія}', 2.5),
    ( 4, 'Тіні забутих предків', 2019, 160, 'Віхола', '{Коцюбинський}', '{Роман}', 3),
    ( 5, 'Земля', 2017, 368, 'Фоліо', '{Кобилянська}', '{Роман}', 1),
    ( 6, 'Місто', 2021, 320, 'Віхола', '{Підмогильний}', '{Роман}', 4),
    ( 7, 'Я (Романтика)', 2020, 224, 'Фоліо', '{Хвильовий}', '{Роман}', 1.5),
    ( 8, 'Інтернат', 2017, 336, 'Видавництво Старого Лева', '{Жадан}', '{Роман}', 5),
    ( 9, 'Ворошиловград', 2019, 448, 'Фоліо', '{Жадан}', '{Роман}', 3.5),
    (10, 'Московіада', 2018, 288, 'Віхола', '{Андрухович}', '{Роман}', 2),
    (11, 'Музей покинутих секретів', 2010, 832, 'Фоліо', '{Забужко}', '{Роман,Історія}', 1.5),
    (12, 'Солодка Даруся', 2019, 224, 'Видавництво Старого Лева', '{Матіос}', '{Роман}', 3),
    (13, 'Сірі бджоли', 2019, 400, 'Фоліо', '{Курков}', '{Роман}', 2.5),
    (14, 'Чорний ворон', 2017, 384, 'Клуб Сімейного Дозвілля', '{Шкляр}', '{Роман,Історія}', 3),
    (15, 'Маруся Чурай', 2020, 224, 'А-ба-ба-га-ла-ма-га', '{Костенко}', '{Поезія,Історія}', 2),
    (16, 'Тигролови', 2021, 288, 'Фоліо', '{Багряний}', '{Роман}', 3.5),
    (17, 'Пригоди Тореадорів з Васюківки', 2018, 480, 'А-ба-ба-га-ла-ма-га', '{Нестайко}', '{"Дитяча література"}', 4),
    (18, '1984', 2021, 312, 'Клуб Сімейного Дозвілля', '{Орвелл}', '{Фантастика,Роман}', 5),
    (19, 'Колгосп тварин', 2020, 128, 'Видавництво Старого Лева', '{Орвелл}', '{Роман}', 3),
    (20, '451 градус за Фаренгейтом', 2019, 208, 'Клуб Сімейного Дозвілля', '{Бредбері}', '{Фантастика}', 3.5),
    (21, 'Марсіанські хроніки', 2020, 320, 'Клуб Сімейного Дозвілля', '{Бредбері}', '{Фантастика}', 1.5),
    (22, 'Убивство у «Східному експресі»', 2021, 256, 'Клуб Сімейного Дозвілля', '{Крісті}', '{Детектив}', 4),
    (23, 'І не лишилось жодного', 2020, 288, 'Клуб Сімейного Дозвілля', '{Крісті}', '{Детектив}', 3),
    (24, 'Пригоди Шерлока Голмса', 2019, 352, 'А-ба-ба-га-ла-ма-га', '{"Конан Дойл"}', '{Детектив}', 2.5),
    (25, 'Sapiens. Людина розумна', 2018, 512, 'Наш формат', '{Харарі}', '{Історія,"Наукова література"}', 4.5),
    (26, 'Homo Deus. За лаштунками майбутнього', 2019, 464, 'Наш формат', '{Харарі}', '{"Наукова література",Філософія}', 2),
    (27, 'Коротка історія часу', 2019, 224, 'Наш формат', '{Гокінг}', '{"Наукова література"}', 2.5),
    (28, 'Маленький принц', 2020, 112, 'А-ба-ба-га-ла-ма-га', '{"де Сент-Екзюпері"}', '{"Дитяча література",Філософія}', 3),
    (29, 'Людина в пошуках справжнього сенсу', 2019, 160, 'Клуб Сімейного Дозвілля', '{Франкл}', '{Психологія,Філософія}', 4),
    (30, 'Чума', 2021, 320, 'Видавництво Старого Лева', '{Камю}', '{Роман,Філософія}', 2),
    (31, 'Українська новела. Антологія', 2020, 400, 'Фоліо', '{Франко,Коцюбинський,Кобилянська}', '{Роман}', 1);

INSERT INTO books (isbn, title, publisher_id, publication_year, page_count, language)
SELECT pg_temp.make_isbn(sb.n), sb.title, p.id, sb.year, sb.pages, 'uk'
FROM seed_books sb
JOIN publishers p ON p.name = sb.publisher
ORDER BY sb.n;

INSERT INTO book_authors (book_id, author_id, author_order)
SELECT b.id, a.id, x.ord
FROM seed_books sb
JOIN books b ON b.isbn = pg_temp.make_isbn(sb.n)
CROSS JOIN LATERAL unnest(sb.authors) WITH ORDINALITY AS x(last_name, ord)
JOIN authors a ON a.last_name = x.last_name;

INSERT INTO book_genres (book_id, genre_id)
SELECT b.id, g.id
FROM seed_books sb
JOIN books b ON b.isbn = pg_temp.make_isbn(sb.n)
CROSS JOIN LATERAL unnest(sb.genres) AS x(genre_name)
JOIN genres g ON g.name = x.genre_name;

-- Від 2 до 4 примірників кожної книги.
INSERT INTO book_copies (book_id, condition, price, acquired_on)
SELECT b.id,
       (ARRAY['new', 'good', 'good', 'worn'])[1 + (b.id + c) % 4],
       150 + (b.id * 37 + c * 11) % 300,
       current_date - (400 + (b.id * 13 + c * 7) % 600)
FROM books b
CROSS JOIN LATERAL generate_series(1, 2 + b.id % 3) AS c;

-- ---------------------------------------------------------------------------
-- Читачі
-- ---------------------------------------------------------------------------

INSERT INTO members (first_name, last_name, email, phone, birth_date, plan_id, registered_at)
SELECT v.first_name,
       v.last_name,
       v.email,
       '+38067' || lpad((1000000 + v.n * 7919 % 8999999)::text, 7, '0'),
       DATE '1960-01-01' + (v.n * 1777 % 16000),
       (SELECT id FROM membership_plans WHERE code = v.plan),
       now() - make_interval(days => 400 + v.n * 7)
FROM (VALUES
    ( 1, 'Олена', 'Ковальчук', 'o.kovalchuk@example.com', 'student'),
    ( 2, 'Андрій', 'Мельник', 'a.melnyk@example.com', 'standard'),
    ( 3, 'Ірина', 'Бондаренко', 'i.bondarenko@example.com', 'premium'),
    ( 4, 'Дмитро', 'Шевчук', 'd.shevchuk@example.com', 'student'),
    ( 5, 'Наталія', 'Ткаченко', 'n.tkachenko@example.com', 'standard'),
    ( 6, 'Максим', 'Кравченко', 'm.kravchenko@example.com', 'student'),
    ( 7, 'Юлія', 'Олійник', 'yu.oliinyk@example.com', 'premium'),
    ( 8, 'Сергій', 'Шевченко', 's.shevchenko@example.com', 'standard'),
    ( 9, 'Тетяна', 'Поліщук', 't.polishchuk@example.com', 'student'),
    (10, 'Олександр', 'Бойко', 'o.boiko@example.com', 'standard'),
    (11, 'Марія', 'Ковальова', 'm.kovalova@example.com', 'student'),
    (12, 'Віктор', 'Савченко', 'v.savchenko@example.com', 'standard'),
    (13, 'Анна', 'Руденко', 'a.rudenko@example.com', 'premium'),
    (14, 'Богдан', 'Марченко', 'b.marchenko@example.com', 'student'),
    (15, 'Катерина', 'Лисенко', 'k.lysenko@example.com', 'standard'),
    (16, 'Роман', 'Мороз', 'r.moroz@example.com', 'student'),
    (17, 'Оксана', 'Гончаренко', 'o.honcharenko@example.com', 'standard'),
    (18, 'Павло', 'Клименко', 'p.klymenko@example.com', 'premium'),
    (19, 'Світлана', 'Павленко', 's.pavlenko@example.com', 'standard'),
    (20, 'Ігор', 'Литвиненко', 'i.lytvynenko@example.com', 'student'),
    (21, 'Людмила', 'Кузьменко', 'l.kuzmenko@example.com', 'standard'),
    (22, 'Тарас', 'Іваненко', 't.ivanenko@example.com', 'student'),
    (23, 'Вікторія', 'Захарченко', 'v.zakharchenko@example.com', 'standard'),
    (24, 'Євген', 'Петренко', 'ye.petrenko@example.com', 'premium'),
    (25, 'Софія', 'Сидоренко', 's.sydorenko@example.com', 'student'),
    (26, 'Артем', 'Романенко', 'a.romanenko@example.com', 'standard'),
    (27, 'Галина', 'Карпенко', 'h.karpenko@example.com', 'standard'),
    (28, 'Василь', 'Остапенко', 'v.ostapenko@example.com', 'student'),
    (29, 'Дарина', 'Федоренко', 'd.fedorenko@example.com', 'student'),
    (30, 'Микола', 'Тимошенко', 'm.tymoshenko@example.com', 'standard'),
    (31, 'Ольга', 'Гаврилюк', 'o.havryliuk@example.com', 'premium'),
    (32, 'Степан', 'Яковенко', 's.yakovenko@example.com', 'standard'),
    (33, 'Лілія', 'Василенко', 'l.vasylenko@example.com', 'student'),
    (34, 'Назар', 'Зінченко', 'n.zinchenko@example.com', 'student'),
    (35, 'Валентина', 'Дмитренко', 'v.dmytrenko@example.com', 'standard'),
    (36, 'Остап', 'Приходько', 'o.prykhodko@example.com', 'standard')
) AS v(n, first_name, last_name, email, plan);

-- ---------------------------------------------------------------------------
-- Симуляція видач за останні 365 днів
-- ---------------------------------------------------------------------------

DO $$
DECLARE
    v_day          date;
    v_new_loans    integer;
    v_member_id    integer;
    v_copy_id      integer;
    v_period       integer;
    v_daily_fine   numeric;
    v_loaned_at    timestamptz;
    v_due_at       timestamptz;
    v_renewed      boolean;
    v_duration     integer;
    v_loan_id      bigint;
    v_season       numeric;
    r              record;
BEGIN
    PERFORM setseed(0.42);

    -- Запланована дата повернення для кожної видачі (лише для симуляції).
    CREATE TEMP TABLE seed_loan_plan (
        loan_id          bigint PRIMARY KEY,
        planned_return   date NOT NULL
    ) ON COMMIT DROP;

    -- "Активність" читача: одні ходять до бібліотеки щотижня, інші рідко.
    CREATE TEMP TABLE seed_member_weight ON COMMIT DROP AS
    SELECT id AS member_id, 0.3 + (id * 7 % 10) / 3.0 AS weight FROM members;

    CREATE TEMP TABLE seed_book_weight ON COMMIT DROP AS
    SELECT b.id AS book_id, sb.popularity AS weight
    FROM books b JOIN seed_books sb ON b.isbn = pg_temp.make_isbn(sb.n);

    FOR v_day IN
        SELECT d::date FROM generate_series(current_date - 365, current_date - 1, interval '1 day') AS d
    LOOP
        -- 1. Повернення, заплановані на цей день.
        FOR r IN
            SELECT l.id, l.copy_id, l.due_at, l.loaned_at, p.daily_fine
            FROM seed_loan_plan lp
            JOIN loans l ON l.id = lp.loan_id
            JOIN members m ON m.id = l.member_id
            JOIN membership_plans p ON p.id = m.plan_id
            WHERE lp.planned_return = v_day AND l.status = 'active'
        LOOP
            UPDATE loans
            SET status = 'returned',
                returned_at = greatest(v_day + time '10:00' + random() * interval '8 hours', r.loaned_at)
            WHERE id = r.id;

            UPDATE book_copies SET status = 'available' WHERE id = r.copy_id;

            -- Пеня за кожен розпочатий день прострочення (не більше 60 днів),
            -- так само, як рахує застосунок.
            INSERT INTO fines (loan_id, reason, amount, issued_at, paid_at)
            SELECT l.id,
                   'late_return',
                   least(ceil(extract(epoch FROM l.returned_at - l.due_at) / 86400), 60) * r.daily_fine,
                   l.returned_at,
                   CASE WHEN random() < 0.85
                        THEN least(l.returned_at + random() * interval '10 days', now())
                   END
            FROM loans l
            WHERE l.id = r.id AND l.returned_at > l.due_at AND r.daily_fine > 0;
        END LOOP;

        -- 2. Нові видачі. Восени й узимку читають більше, влітку менше.
        v_season := CASE
            WHEN extract(month FROM v_day) IN (9, 10, 11, 12, 1, 2) THEN 1.4
            WHEN extract(month FROM v_day) IN (6, 7, 8) THEN 0.6
            ELSE 1.0
        END;
        -- У неділю бібліотека не працює.
        IF extract(isodow FROM v_day) = 7 THEN
            CONTINUE;
        END IF;
        v_new_loans := floor(random() * 5 * v_season)::integer;

        FOR i IN 1..v_new_loans LOOP
            -- Читач, який на цей момент зареєстрований і не вичерпав ліміт.
            -- ORDER BY -ln(random()) / weight - зважений випадковий вибір.
            SELECT m.id, p.loan_period_days, p.daily_fine
            INTO v_member_id, v_period, v_daily_fine
            FROM members m
            JOIN membership_plans p ON p.id = m.plan_id
            JOIN seed_member_weight w ON w.member_id = m.id
            WHERE m.registered_at::date <= v_day
              AND (SELECT count(*) FROM loans l
                   WHERE l.member_id = m.id AND l.status = 'active') < p.max_active_loans
            ORDER BY -ln(1 - random()) / w.weight
            LIMIT 1;

            SELECT c.id INTO v_copy_id
            FROM book_copies c
            JOIN seed_book_weight w ON w.book_id = c.book_id
            WHERE c.status = 'available'
              AND NOT EXISTS (
                  SELECT 1 FROM loans l
                  JOIN book_copies c2 ON c2.id = l.copy_id
                  WHERE l.member_id = v_member_id AND l.status = 'active' AND c2.book_id = c.book_id
              )
            ORDER BY -ln(1 - random()) / w.weight
            LIMIT 1;

            CONTINUE WHEN v_member_id IS NULL OR v_copy_id IS NULL;

            v_loaned_at := v_day + time '09:00' + random() * interval '9 hours';
            v_renewed := random() < 0.12;
            v_due_at := v_loaned_at + make_interval(days => v_period * CASE WHEN v_renewed THEN 2 ELSE 1 END);

            INSERT INTO loans (copy_id, member_id, loaned_at, due_at, status, renewals_count, version)
            VALUES (v_copy_id, v_member_id, v_loaned_at, v_due_at, 'active',
                    CASE WHEN v_renewed THEN 1 ELSE 0 END,
                    CASE WHEN v_renewed THEN 2 ELSE 1 END)
            RETURNING id INTO v_loan_id;

            UPDATE book_copies SET status = 'on_loan' WHERE id = v_copy_id;

            -- Більшість повертає вчасно, приблизно кожен п'ятий - із запізненням.
            IF random() < 0.2 THEN
                v_duration := extract(day FROM v_due_at - v_loaned_at)::integer + 1 + floor(random() * 45)::integer;
            ELSE
                v_duration := 3 + floor(random() * (extract(day FROM v_due_at - v_loaned_at) - 3))::integer;
            END IF;

            -- Якщо дата повернення ще не настала, книга лишається на руках.
            INSERT INTO seed_loan_plan (loan_id, planned_return)
            VALUES (v_loan_id, v_day + v_duration);
        END LOOP;
    END LOOP;

    -- 3. Черга бронювань на книги, усі примірники яких зараз на руках.
    INSERT INTO reservations (book_id, member_id, status, created_at)
    SELECT DISTINCT ON (b.id) b.id, m.id, 'waiting', now() - interval '2 days'
    FROM books b
    CROSS JOIN LATERAL (
        SELECT m.id FROM members m
        WHERE NOT EXISTS (
            SELECT 1 FROM loans l JOIN book_copies c ON c.id = l.copy_id
            WHERE l.member_id = m.id AND l.status = 'active' AND c.book_id = b.id
        )
        ORDER BY (m.id * 31 + b.id) % 37
        LIMIT 1
    ) m
    WHERE NOT EXISTS (
        SELECT 1 FROM book_copies c WHERE c.book_id = b.id AND c.status = 'available'
    );

    -- Кілька закритих бронювань в історії.
    INSERT INTO reservations (book_id, member_id, status, created_at, closed_at)
    SELECT b.id, m.id, s.status, s.created_at, s.created_at + interval '4 days'
    FROM (VALUES
        ( 8, 'i.bondarenko@example.com', 'fulfilled', now() - interval '200 days'),
        (18, 'n.tkachenko@example.com', 'fulfilled', now() - interval '150 days'),
        (25, 't.polishchuk@example.com', 'cancelled', now() - interval '90 days'),
        ( 6, 'b.marchenko@example.com', 'cancelled', now() - interval '40 days')
    ) AS s(book_n, email, status, created_at)
    JOIN books b ON b.isbn = pg_temp.make_isbn(s.book_n)
    JOIN members m ON m.email = s.email;

    -- 4. Двоє читачів, які закрили абонемент (м'яке видалення).
    -- Обираємо тих, у кого немає книг на руках, боргів і відкритих бронювань.
    UPDATE members
    SET deleted_at = now() - interval '10 days'
    WHERE id IN (
        SELECT m.id FROM members m
        WHERE NOT EXISTS (SELECT 1 FROM loans l WHERE l.member_id = m.id AND l.status = 'active')
          AND NOT EXISTS (SELECT 1 FROM fines f JOIN loans l ON l.id = f.loan_id
                          WHERE l.member_id = m.id AND f.paid_at IS NULL)
          AND NOT EXISTS (SELECT 1 FROM reservations rs
                          WHERE rs.member_id = m.id AND rs.status IN ('waiting', 'ready'))
          AND NOT EXISTS (SELECT 1 FROM loans l
                          WHERE l.member_id = m.id AND l.returned_at > now() - interval '10 days')
        ORDER BY m.id DESC
        LIMIT 2
    );

    RAISE NOTICE 'Демо-дані: книг %, примірників %, читачів %, видач %, на руках %, штрафів %',
        (SELECT count(*) FROM books),
        (SELECT count(*) FROM book_copies),
        (SELECT count(*) FROM members),
        (SELECT count(*) FROM loans),
        (SELECT count(*) FROM loans WHERE status = 'active'),
        (SELECT count(*) FROM fines);
END;
$$;

DROP TABLE seed_books;
DROP FUNCTION pg_temp.make_isbn(integer);
