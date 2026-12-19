# Запити

У цьому файлі описано всі запити застосунку: спочатку аналітичні, потім прості.
Аналітичні запити лежать у коді як SQL (`src/library/repositories/analytics_repository.py`),
прості побудовані через SQLAlchemy - для них наведено SQL, який генерує ORM.

Як виконати запити в DBeaver: відкрийте SQL-редактор для бази `library`,
вставте запит і запустіть (Ctrl+Enter). DBeaver сам запитає значення
параметрів `:date_from`, `:date_to` тощо. Значення дат вводьте в лапках,
наприклад `'2026-01-01'`.

Приклади виводу отримано на демо-даних (`seed/demo_data.sql`). Демо-дані
генеруються відносно поточної дати, тому на вашій машині числа будуть іншими,
але структура результату така сама.

## Аналітичні запити

### Запит 1: Найпопулярніші книги в кожному жанрі

**Бізнес-питання:**
Які книги найчастіше беруть у кожному жанрі за обраний період і яку частку
всіх видач жанру забирає кожна з них? Відповідь допомагає вирішити, які книги
докупити, а які варто виставити на видне місце.

**SQL-запит:**

```sql
WITH book_loans AS (
    SELECT c.book_id,
           COUNT(*) AS loans_count
    FROM loans l
    JOIN book_copies c ON c.id = l.copy_id
    WHERE l.loaned_at >= CAST(:date_from AS timestamptz)
      AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY c.book_id
),
ranked AS (
    SELECT g.name AS genre,
           b.id AS book_id,
           b.title,
           bl.loans_count,
           DENSE_RANK() OVER (PARTITION BY g.id ORDER BY bl.loans_count DESC) AS rank_in_genre,
           ROUND(100.0 * bl.loans_count / SUM(bl.loans_count) OVER (PARTITION BY g.id), 1)
               AS share_of_genre_pct
    FROM book_loans bl
    JOIN books b ON b.id = bl.book_id
    JOIN book_genres bg ON bg.book_id = b.id
    JOIN genres g ON g.id = bg.genre_id
)
SELECT r.genre,
       r.rank_in_genre,
       r.book_id,
       r.title,
       (SELECT string_agg(a.first_name || ' ' || a.last_name, ', ' ORDER BY ba.author_order)
        FROM book_authors ba
        JOIN authors a ON a.id = ba.author_id
        WHERE ba.book_id = r.book_id) AS authors,
       r.loans_count,
       r.share_of_genre_pct
FROM ranked r
WHERE r.rank_in_genre <= :top_n
ORDER BY r.genre, r.rank_in_genre, r.title;
```

**Пояснення:**
- CTE `book_loans` рахує кількість видач кожної книги за період. Видача
  пов'язана з книгою через примірник, тому потрібен JOIN `loans` з `book_copies`.
- CTE `ranked` додає жанри (JOIN `books`, `book_genres`, `genres`) і дві віконні функції:
  - `DENSE_RANK() OVER (PARTITION BY g.id ...)` - місце книги в межах свого жанру.
    DENSE_RANK обрано замість ROW_NUMBER, щоб книги з однаковою кількістю видач
    ділили місце і жодна з них не "випадала" з топу випадково.
  - `SUM(...) OVER (PARTITION BY g.id)` - загальна кількість видач жанру,
    від якої рахується частка книги у відсотках.
- Книга може належати кільком жанрам, тоді вона бере участь у рейтингу кожного з них.
- Корельований підзапит зі `string_agg` збирає авторів у рядок у порядку `author_order`.
- Фільтр `rank_in_genre <= :top_n` можна застосувати лише після обчислення
  віконної функції, тому він винесений у зовнішній запит.

**Приклад виводу** (період - 2026 рік, `top_n = 2`, фрагмент):

| genre | rank_in_genre | title | authors | loans_count | share_of_genre_pct |
|-------|---------------|-------|---------|-------------|--------------------|
| Детектив | 1 | І не лишилось жодного | Агата Крісті | 31 | 44.3 |
| Детектив | 2 | Убивство у "Східному експресі" | Агата Крісті | 25 | 35.7 |
| Дитяча література | 1 | Пригоди Тореадорів з Васюківки | Всеволод Нестайко | 34 | 53.1 |
| Дитяча література | 2 | Маленький принц | Антуан де Сент-Екзюпері | 30 | 46.9 |
| Драма | 1 | Лісова пісня | Леся Українка | 15 | 100.0 |
| Роман | 1 | Інтернат | Сергій Жадан | 36 | 10.5 |
| Роман | 2 | Чорний ворон | Василь Шкляр | 30 | 8.8 |
| Фантастика | 1 | 451 градус за Фаренгейтом | Рей Бредбері | 27 | 47.4 |
| Фантастика | 2 | 1984 | Джордж Орвелл | 17 | 29.8 |

Висновок з прикладу: у жанрі "Роман" лідер забирає лише 10% видач (жанр
широкий і попит розподілений), а в дитячій літературі дві книги дають усі видачі.

---

### Запит 2: Помісячна динаміка видач

**Бізнес-питання:**
Як змінюється кількість видач від місяця до місяця? Скільки читачів активні,
скільки днів у середньому тримають книгу і чи росте кількість прострочень?
Чи є сезонність?

**SQL-запит:**

```sql
WITH months AS (
    SELECT generate_series(
               date_trunc('month', CAST(:date_from AS timestamptz)),
               date_trunc('month', CAST(:date_to AS timestamptz) - interval '1 microsecond'),
               interval '1 month'
           ) AS month_start
),
monthly AS (
    SELECT m.month_start,
           COUNT(l.id) AS loans_count,
           COUNT(DISTINCT l.member_id) AS active_readers,
           ROUND(AVG(EXTRACT(EPOCH FROM l.returned_at - l.loaned_at) / 86400), 1) AS avg_days_held,
           COUNT(l.id) FILTER (WHERE l.returned_at > l.due_at) AS late_returns
    FROM months m
    LEFT JOIN loans l
           ON l.loaned_at >= m.month_start
          AND l.loaned_at <  m.month_start + interval '1 month'
          AND l.loaned_at >= CAST(:date_from AS timestamptz)
          AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY m.month_start
)
SELECT to_char(month_start, 'YYYY-MM') AS month,
       loans_count,
       active_readers,
       avg_days_held,
       late_returns,
       loans_count - LAG(loans_count) OVER w AS change_vs_prev,
       ROUND(100.0 * (loans_count - LAG(loans_count) OVER w)
             / NULLIF(LAG(loans_count) OVER w, 0), 1) AS change_pct,
       ROUND(AVG(loans_count) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 1) AS moving_avg_3m
FROM monthly
WINDOW w AS (ORDER BY month_start)
ORDER BY month_start;
```

**Пояснення:**
- `generate_series` будує повний список місяців періоду. Без нього місяць, у
  якому не було жодної видачі, просто зник би зі звіту, і LAG порівнював би
  несусідні місяці.
- `LEFT JOIN` з видачами зберігає порожні місяці (`COUNT(l.id)` дає 0, бо
  `COUNT` по стовпцю не рахує NULL).
- `COUNT(DISTINCT l.member_id)` - кількість різних читачів за місяць.
- `AVG(returned_at - loaned_at)` - середня тривалість видачі в днях; для
  книг, які ще на руках, `returned_at` порожній і в середнє не входить.
- `COUNT(...) FILTER (WHERE ...)` - умовна агрегація: кількість повернень із запізненням.
- Віконні функції:
  - `LAG(loans_count)` - значення попереднього місяця, звідси абсолютна
    і відносна зміна. `NULLIF(..., 0)` захищає від ділення на нуль: якщо в
    попередньому місяці видач не було, відсоток не визначений (NULL).
  - `AVG(...) OVER (ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)` - ковзне
    середнє за три місяці, яке згладжує випадкові коливання.
  - `WINDOW w` - іменоване вікно, щоб не повторювати `ORDER BY month_start`.
- План виконання (EXPLAIN) показує використання індексу `idx_loans_loaned_at`.

**Приклад виводу** (2026 рік):

| month | loans_count | active_readers | avg_days_held | late_returns | change_vs_prev | change_pct | moving_avg_3m |
|-------|-------------|----------------|---------------|--------------|----------------|------------|---------------|
| 2026-01 | 104 | 32 | 23.3 | 24 | | | 104.0 |
| 2026-02 | 61 | 27 | 22.2 | 9 | -43 | -41.3 | 82.5 |
| 2026-03 | 38 | 22 | 22.9 | 6 | -23 | -37.7 | 67.7 |
| 2026-04 | 66 | 28 | 22.4 | 9 | 28 | 73.7 | 55.0 |
| 2026-05 | 48 | 24 | 26.1 | 11 | -18 | -27.3 | 50.7 |
| 2026-06 | 24 | 18 | 20.3 | 4 | -24 | -50.0 | 46.0 |
| 2026-07 | 32 | 19 | 24.2 | 5 | 8 | 33.3 | 34.7 |
| 2026-08 | 23 | 15 | 20.9 | 3 | -9 | -28.1 | 26.3 |
| 2026-09 | 65 | 31 | 22.9 | 13 | 42 | 182.6 | 40.0 |
| 2026-10 | 59 | 28 | 17.4 | 8 | -6 | -9.2 | 49.0 |
| 2026-11 | 70 | 27 | 14.2 | 2 | 11 | 18.6 | 64.7 |
| 2026-12 | 70 | 26 | 6.9 | 0 | 0 | 0.0 | 66.3 |

Висновок з прикладу: влітку видач приблизно вдвічі менше, у вересні попит
різко відновлюється (+182%). Низьке `avg_days_held` в останні місяці
пояснюється тим, що багато книг ще на руках і в середнє поки не потрапили.

---

### Запит 3: Сегментація читачів за активністю та дисципліною

**Бізнес-питання:**
Хто з читачів найактивніший, хто регулярно порушує терміни, і як активність
пов'язана з кількістю прострочень і сумою штрафів? Відповідь потрібна, щоб
запропонувати активним читачам розширений тариф, а порушникам - нагадування.

**SQL-запит:**

```sql
WITH member_loans AS (
    SELECT m.id AS member_id,
           m.card_number,
           m.first_name || ' ' || m.last_name AS full_name,
           p.name AS plan,
           COUNT(l.id) AS loans_count,
           COUNT(l.id) FILTER (
               WHERE l.returned_at > l.due_at
                  OR (l.returned_at IS NULL AND l.due_at < CAST(:as_of AS timestamptz))
           ) AS late_count,
           ROUND(AVG(EXTRACT(EPOCH FROM l.returned_at - l.loaned_at) / 86400), 1) AS avg_days_held
    FROM members m
    JOIN membership_plans p ON p.id = m.plan_id
    JOIN loans l ON l.member_id = m.id
    WHERE m.deleted_at IS NULL
      AND l.loaned_at >= CAST(:date_from AS timestamptz)
      AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY m.id, m.card_number, m.first_name, m.last_name, p.name
    HAVING COUNT(l.id) >= :min_loans
),
member_fines AS (
    SELECT l.member_id,
           SUM(f.amount) AS fines_total
    FROM fines f
    JOIN loans l ON l.id = f.loan_id
    WHERE l.loaned_at >= CAST(:date_from AS timestamptz)
      AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY l.member_id
),
scored AS (
    SELECT ml.*,
           COALESCE(mf.fines_total, 0) AS fines_total,
           ROUND(100.0 * ml.late_count / ml.loans_count, 1) AS late_rate_pct,
           NTILE(4) OVER (ORDER BY ml.loans_count DESC, ml.member_id) AS activity_quartile
    FROM member_loans ml
    LEFT JOIN member_fines mf ON mf.member_id = ml.member_id
)
SELECT member_id, card_number, full_name, plan, loans_count, late_count,
       late_rate_pct, avg_days_held, fines_total, activity_quartile,
       CASE
           WHEN late_rate_pct >= 30 THEN 'Часто порушує терміни'
           WHEN activity_quartile = 1 THEN 'Найактивніший'
           WHEN activity_quartile = 4 THEN 'Епізодичний'
           ELSE 'Постійний'
       END AS segment
FROM scored
ORDER BY loans_count DESC, late_rate_pct, member_id;
```

**Пояснення:**
- `member_loans` - JOIN трьох таблиць (`members`, `membership_plans`, `loans`)
  з групуванням по читачу. М'яко видалені читачі відкидаються умовою `deleted_at IS NULL`.
- Прострочення рахуються через `FILTER`: книга повернута пізніше терміну
  **або** ще не повернута, хоча термін минув на дату `:as_of`.
- `HAVING COUNT(l.id) >= :min_loans` відкидає читачів з малою кількістю
  видач, для яких відсоток прострочень не показовий. Це умова на агрегат,
  тому вона в HAVING, а не в WHERE.
- Штрафи рахуються в окремому CTE `member_fines`. Якби приєднати `fines` в
  `member_loans` напряму, кожна видача зі штрафом подвоювала б рядки і
  `COUNT(l.id)` дав би завищене значення.
- `NTILE(4)` ділить читачів на чотири рівні групи за кількістю видач (квартилі).
- `CASE` визначає сегмент. Порядок умов важливий: спочатку перевіряється
  дисципліна, тому активний читач з частими простроченнями потрапить у
  "Часто порушує терміни", а не в "Найактивніший".

**Приклад виводу** (2026 рік, `min_loans = 5`, перші рядки):

| full_name | plan | loans_count | late_count | late_rate_pct | avg_days_held | fines_total | activity_quartile | segment |
|-----------|------|-------------|------------|---------------|---------------|-------------|-------------------|---------|
| Юлія Олійник | Розширений | 40 | 5 | 12.5 | 20.6 | 363.00 | 1 | Найактивніший |
| Олена Ковальчук | Студентський | 35 | 6 | 17.1 | 21.0 | 182.00 | 1 | Найактивніший |
| Євген Петренко | Розширений | 32 | 6 | 18.8 | 21.6 | 324.00 | 1 | Найактивніший |
| Марія Ковальова | Студентський | 27 | 8 | 29.6 | 36.6 | 472.00 | 1 | Найактивніший |
| Оксана Гончаренко | Стандартний | 26 | 4 | 15.4 | 12.3 | 115.00 | 2 | Постійний |
| Андрій Мельник | Стандартний | 25 | 8 | 32.0 | 25.3 | 820.00 | 2 | Часто порушує терміни |

Висновок з прикладу: серед показаних рядків найбільша сума штрафів (820 грн)
не в найактивнішого читача, а в читача зі стандартним тарифом (у нього
найвища пеня за день), який часто запізнюється.

## Прості запити

Ці запити побудовані через SQLAlchemy. Нижче - SQL, який генерує ORM
(параметри замінено на назви). Подивитися фактичний SQL можна, створивши
engine з `echo=True` (`create_db_engine(echo=True)`).

### Запит 4: Пошук книг з фільтрами та пагінацією

Код: `book_repository.search_books`. Використовує WHERE з ILIKE, JOIN з
видавництвом, фільтр за жанром, ORDER BY і LIMIT/OFFSET. Окремим запитом
`COUNT(*)` рахується загальна кількість для пагінації.

```sql
SELECT books.id, books.isbn, books.title, books.publication_year,
       publishers.name AS publisher,
       (SELECT count(book_copies.id) FROM book_copies
        WHERE book_copies.book_id = books.id AND book_copies.status = 'available') AS available_copies,
       (SELECT count(book_copies.id) FROM book_copies
        WHERE book_copies.book_id = books.id) AS total_copies
FROM books
JOIN publishers ON books.publisher_id = publishers.id
WHERE (books.title ILIKE :pattern
       OR EXISTS (SELECT * FROM book_authors, authors
                  WHERE book_authors.book_id = books.id
                    AND book_authors.author_id = authors.id
                    AND authors.last_name ILIKE :pattern))
  AND EXISTS (SELECT * FROM book_genres
              WHERE book_genres.book_id = books.id AND book_genres.genre_id = :genre_id)
ORDER BY books.title, books.id
LIMIT :limit OFFSET :offset;
```

Символи `%` і `_` у пошуковому рядку екрануються, щоб запит "100%" шукав
саме текст "100%", а не "100 і будь-що".

### Запит 5: Книги на руках у читача

Код: `loan_repository.list_active_loans_for_member`. JOIN двох таблиць,
фільтр, сортування за терміном повернення.

```sql
SELECT loans.id AS loan_id, books.title AS book_title, book_copies.inventory_number,
       loans.loaned_at, loans.due_at, loans.renewals_count, loans.version
FROM loans
JOIN book_copies ON loans.copy_id = book_copies.id
JOIN books ON book_copies.book_id = books.id
WHERE loans.member_id = :member_id AND loans.status = 'active'
ORDER BY loans.due_at, loans.id;
```

### Запит 6: Прострочені видачі

Код: `loan_repository.list_overdue_loans`. Список для обдзвону боржників,
найдавніші прострочення спочатку, з пагінацією. Використовує частковий
індекс `idx_loans_due_active`.

```sql
SELECT loans.id AS loan_id, members.id AS member_id, members.card_number,
       members.first_name, members.last_name, members.email,
       books.title AS book_title, book_copies.inventory_number, loans.due_at
FROM loans
JOIN members ON loans.member_id = members.id
JOIN book_copies ON loans.copy_id = book_copies.id
JOIN books ON book_copies.book_id = books.id
WHERE loans.status = 'active' AND loans.due_at < :now
ORDER BY loans.due_at, loans.id
LIMIT :limit OFFSET :offset;
```

### Запит 7: Активні читачі

Код: `member_repository.list_active_members`. М'яко видалені читачі
відфільтровуються умовою `deleted_at IS NULL`.

```sql
SELECT members.id, members.card_number, members.first_name, members.last_name,
       members.email, membership_plans.code AS plan_code, members.registered_at
FROM members
JOIN membership_plans ON members.plan_id = membership_plans.id
WHERE members.deleted_at IS NULL
  AND membership_plans.code = :plan_code      -- лише якщо передано фільтр
ORDER BY members.last_name, members.first_name, members.id
LIMIT :limit OFFSET :offset;
```
