# Схема бази даних

База даних описує роботу невеликої бібліотеки: каталог книг і їхніх фізичних
примірників, читачів з тарифними планами, видачі, бронювання та штрафи.
Схему створюють SQL-міграції з каталогу `migrations/`, СУБД - PostgreSQL 16.

## ER-діаграма

![ER-діаграма](erd.png)

Вихідний код діаграми лежить у файлі [erd.mmd](erd.mmd) (формат Mermaid).
GitHub показує його як діаграму і безпосередньо:

```mermaid
erDiagram
    publishers ||--o{ books : "видає"
    books ||--|{ book_authors : "написана"
    authors ||--o{ book_authors : "автор"
    books ||--|{ book_genres : "належить"
    genres ||--o{ book_genres : "жанр"
    books ||--o{ book_copies : "примірники"
    membership_plans ||--o{ members : "тариф"
    members ||--o{ loans : "бере"
    book_copies ||--o{ loans : "видається"
    loans ||--o{ fines : "штрафи"
    books ||--o{ reservations : "бронюють"
    members ||--o{ reservations : "бронює"
    book_copies |o--o{ reservations : "відкладено"
```

Таку саму діаграму можна згенерувати в DBeaver: правий клік на схемі
`public` -> View Diagram (докладніше в README).

## Загальна структура

| Група | Таблиці |
|-------|---------|
| Каталог | `publishers`, `authors`, `genres`, `books`, `book_authors`, `book_genres`, `book_copies` |
| Читачі | `membership_plans`, `members` |
| Обіг книг | `loans`, `reservations`, `fines` |
| Службова | `schema_migrations` (список застосованих міграцій) |

Разом 12 предметних таблиць.

## Опис таблиць

### Таблиця: `publishers`

Призначення: довідник видавництв.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | INTEGER | PRIMARY KEY, IDENTITY | Ідентифікатор |
| name | VARCHAR(200) | NOT NULL, UNIQUE, CHECK не порожня | Назва видавництва |
| city | VARCHAR(100) | NULL | Місто |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час створення запису |

Зв'язки:
- Один-до-багатьох з `books` (видавництво випускає багато книг).

### Таблиця: `authors`

Призначення: автори книг.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | INTEGER | PRIMARY KEY, IDENTITY | Ідентифікатор |
| first_name | VARCHAR(100) | NOT NULL, CHECK не порожнє | Ім'я |
| last_name | VARCHAR(100) | NOT NULL, CHECK не порожнє | Прізвище |
| birth_year | SMALLINT | NULL, CHECK 1000-2100 | Рік народження |
| country | VARCHAR(100) | NULL | Країна |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час створення запису |

Індекси:
- `idx_authors_last_name_trgm` (GIN, pg_trgm) на `last_name` - пошук книг за частиною прізвища автора.

Зв'язки:
- Багато-до-багатьох з `books` через `book_authors`.

### Таблиця: `genres`

Призначення: довідник жанрів.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | INTEGER | PRIMARY KEY, IDENTITY | Ідентифікатор |
| name | VARCHAR(100) | NOT NULL, UNIQUE, CHECK не порожня | Назва жанру |

Зв'язки:
- Багато-до-багатьох з `books` через `book_genres`.

### Таблиця: `books`

Призначення: бібліографічний опис видання. Одна книга може мати кілька
фізичних примірників.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | INTEGER | PRIMARY KEY, IDENTITY | Ідентифікатор |
| isbn | CHAR(13) | NOT NULL, UNIQUE, CHECK `^97[89][0-9]{10}$` | ISBN-13 без дефісів |
| title | VARCHAR(300) | NOT NULL, CHECK не порожня | Назва |
| publisher_id | INTEGER | NOT NULL, FK -> publishers.id ON DELETE RESTRICT | Видавництво |
| publication_year | SMALLINT | NOT NULL, CHECK 1450-2100 | Рік видання |
| page_count | SMALLINT | NOT NULL, CHECK 1-10000 | Кількість сторінок |
| language | CHAR(2) | NOT NULL, DEFAULT 'uk', CHECK `^[a-z]{2}$` | Мова (ISO 639-1) |
| description | TEXT | NULL | Анотація |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час додавання до каталогу |
| updated_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час останньої зміни (тригер) |

Індекси:
- `uq_books_isbn` (UNIQUE) на `isbn` - пошук за ISBN і захист від дублікатів.
- `idx_books_title_trgm` (GIN, pg_trgm) на `title` - пошук за частиною назви (`ILIKE '%...%'`).
- `idx_books_publisher_id` на `publisher_id` - JOIN з видавництвами.

Зв'язки:
- Багато-до-одного з `publishers`.
- Багато-до-багатьох з `authors` і `genres`.
- Один-до-багатьох з `book_copies` і `reservations`.

### Таблиця: `book_authors`

Призначення: зв'язок книг та авторів. Крім пари ключів зберігає порядок
автора на обкладинці.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| book_id | INTEGER | PK, FK -> books.id ON DELETE CASCADE | Книга |
| author_id | INTEGER | PK, FK -> authors.id ON DELETE RESTRICT | Автор |
| author_order | SMALLINT | NOT NULL, DEFAULT 1, CHECK 1-20, UNIQUE (book_id, author_order) | Порядковий номер автора |

Індекси:
- `idx_book_authors_author_id` на `author_id` - усі книги автора (PK починається з `book_id`, тому для зворотного пошуку потрібен окремий індекс).

### Таблиця: `book_genres`

Призначення: зв'язок книг та жанрів.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| book_id | INTEGER | PK, FK -> books.id ON DELETE CASCADE | Книга |
| genre_id | INTEGER | PK, FK -> genres.id ON DELETE RESTRICT | Жанр |

Індекси:
- `idx_book_genres_genre_id` на `genre_id` - книги певного жанру.

### Таблиця: `book_copies`

Призначення: фізичні примірники книг. Видається саме примірник.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | INTEGER | PRIMARY KEY, IDENTITY | Ідентифікатор |
| book_id | INTEGER | NOT NULL, FK -> books.id ON DELETE CASCADE | Книга |
| inventory_number | VARCHAR(10) | NOT NULL, UNIQUE, DEFAULT з послідовності, CHECK `^INV-[0-9]{6}$` | Інвентарний номер |
| status | VARCHAR(12) | NOT NULL, DEFAULT 'available', CHECK зі списку | available, on_loan, reserved, lost, written_off |
| condition | VARCHAR(10) | NOT NULL, DEFAULT 'new', CHECK зі списку | new, good, worn, damaged |
| price | NUMERIC(8,2) | NULL, CHECK >= 0 | Вартість (для розрахунку штрафу за пошкодження) |
| acquired_on | DATE | NOT NULL, DEFAULT CURRENT_DATE | Дата надходження |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час створення запису |
| updated_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час останньої зміни (тригер) |

Додаткове обмеження `uq_book_copies_id_book UNIQUE (id, book_id)` потрібне
для складеного зовнішнього ключа з таблиці `reservations`.

Індекси:
- `idx_book_copies_book_status` на `(book_id, status)` - пошук вільного примірника під час видачі.

### Таблиця: `membership_plans`

Призначення: тарифні плани. Від плану залежать ліміт книг, строк видачі,
кількість продовжень і розмір пені.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | SMALLINT | PRIMARY KEY, IDENTITY | Ідентифікатор |
| code | VARCHAR(20) | NOT NULL, UNIQUE, CHECK `^[a-z_]{3,20}$` | Код плану (standard, student, premium) |
| name | VARCHAR(100) | NOT NULL | Назва |
| max_active_loans | SMALLINT | NOT NULL, CHECK 1-30 | Максимум книг одночасно |
| loan_period_days | SMALLINT | NOT NULL, CHECK 1-90 | Строк видачі в днях |
| max_renewals | SMALLINT | NOT NULL, DEFAULT 1, CHECK 0-5 | Скільки разів можна продовжити |
| daily_fine | NUMERIC(6,2) | NOT NULL, CHECK >= 0 | Пеня за день прострочення, грн |
| annual_fee | NUMERIC(8,2) | NOT NULL, DEFAULT 0, CHECK >= 0 | Річна плата, грн |

Дані заповнює міграція `004_membership_plans.sql`.

### Таблиця: `members`

Призначення: читачі. Використовується м'яке видалення.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | INTEGER | PRIMARY KEY, IDENTITY | Ідентифікатор |
| card_number | VARCHAR(10) | NOT NULL, UNIQUE, DEFAULT з послідовності, CHECK `^LIB-[0-9]{6}$` | Номер читацького квитка |
| first_name | VARCHAR(100) | NOT NULL, CHECK не порожнє | Ім'я |
| last_name | VARCHAR(100) | NOT NULL, CHECK не порожнє | Прізвище |
| email | VARCHAR(255) | NOT NULL, CHECK формат | Електронна пошта |
| phone | VARCHAR(16) | NULL, CHECK `^\+?[0-9]{10,15}$` | Телефон |
| birth_date | DATE | NULL, CHECK >= 1900-01-01 | Дата народження |
| plan_id | SMALLINT | NOT NULL, FK -> membership_plans.id ON DELETE RESTRICT | Тарифний план |
| registered_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Дата реєстрації |
| updated_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час останньої зміни (тригер) |
| deleted_at | TIMESTAMPTZ | NULL, CHECK >= registered_at | Час закриття абонемента (м'яке видалення) |

Індекси:
- `uq_members_email_active` - унікальний частковий індекс на `lower(email) WHERE deleted_at IS NULL`. Email унікальний лише серед активних читачів і без урахування регістру.
- `idx_members_name` на `(last_name, first_name) WHERE deleted_at IS NULL` - список активних читачів за алфавітом.
- `idx_members_plan_id` на `plan_id`.

Зв'язки:
- Багато-до-одного з `membership_plans`.
- Один-до-багатьох з `loans` і `reservations`.

### Таблиця: `loans`

Призначення: видачі примірників читачам.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | BIGINT | PRIMARY KEY, IDENTITY | Ідентифікатор |
| copy_id | INTEGER | NOT NULL, FK -> book_copies.id ON DELETE RESTRICT | Примірник |
| member_id | INTEGER | NOT NULL, FK -> members.id ON DELETE RESTRICT | Читач |
| loaned_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час видачі |
| due_at | TIMESTAMPTZ | NOT NULL, CHECK > loaned_at | Термін повернення |
| returned_at | TIMESTAMPTZ | NULL, CHECK >= loaned_at | Час фактичного повернення |
| status | VARCHAR(10) | NOT NULL, DEFAULT 'active', CHECK active/returned | Статус |
| renewals_count | SMALLINT | NOT NULL, DEFAULT 0, CHECK 0-5 | Кількість продовжень |
| version | INTEGER | NOT NULL, DEFAULT 1, CHECK >= 1 | Версія рядка для оптимістичного блокування |

Обмеження `ck_loans_status_matches_return` гарантує узгодженість:
статус `returned` можливий тоді й лише тоді, коли заповнено `returned_at`.

Індекси:
- `uq_loans_active_copy` - унікальний частковий індекс на `copy_id WHERE status = 'active'`. Один примірник не може бути у двох активних видачах одночасно.
- `idx_loans_member_active` на `member_id WHERE status = 'active'` - підрахунок книг на руках.
- `idx_loans_due_active` на `due_at WHERE status = 'active'` - список прострочених видач.
- `idx_loans_loaned_at` на `loaned_at` - аналітика за періодами.
- `idx_loans_member_loaned_at` на `(member_id, loaned_at)` - історія читача.

Зв'язки:
- Багато-до-одного з `book_copies` і `members`.
- Один-до-багатьох з `fines`.

### Таблиця: `reservations`

Призначення: черга бронювань на книги, усі примірники яких видані.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | BIGINT | PRIMARY KEY, IDENTITY | Ідентифікатор |
| book_id | INTEGER | NOT NULL, FK -> books.id ON DELETE CASCADE | Книга |
| member_id | INTEGER | NOT NULL, FK -> members.id ON DELETE CASCADE | Читач |
| status | VARCHAR(10) | NOT NULL, DEFAULT 'waiting', CHECK зі списку | waiting, ready, fulfilled, cancelled |
| copy_id | INTEGER | NULL, FK (copy_id, book_id) -> book_copies (id, book_id) | Відкладений примірник |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час бронювання (порядок у черзі) |
| ready_until | TIMESTAMPTZ | NULL | До коли примірник чекає на читача |
| closed_at | TIMESTAMPTZ | NULL | Час закриття бронювання |

Обмеження:
- `ck_reservations_ready_has_copy` - у статусі `ready` обов'язково заповнені `copy_id` і `ready_until`.
- `ck_reservations_closed` - `closed_at` заповнено тоді й лише тоді, коли бронювання закрите (fulfilled або cancelled).
- `fk_reservations_copy` - складений ключ: відкладений примірник обов'язково належить заброньованій книзі.

Індекси:
- `uq_reservations_open` - унікальний частковий індекс на `(book_id, member_id) WHERE status IN ('waiting', 'ready')`.
- `idx_reservations_book_queue` на `(book_id, created_at) WHERE status = 'waiting'` - перший у черзі.
- `idx_reservations_member_id` на `member_id`.

### Таблиця: `fines`

Призначення: штрафи за прострочення та пошкодження.

| Стовпець | Тип | Обмеження | Опис |
|----------|-----|-----------|------|
| id | BIGINT | PRIMARY KEY, IDENTITY | Ідентифікатор |
| loan_id | BIGINT | NOT NULL, FK -> loans.id ON DELETE CASCADE | Видача |
| reason | VARCHAR(12) | NOT NULL, CHECK late_return/damage, UNIQUE (loan_id, reason) | Причина |
| amount | NUMERIC(8,2) | NOT NULL, CHECK > 0 | Сума, грн |
| issued_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Час нарахування |
| paid_at | TIMESTAMPTZ | NULL, CHECK >= issued_at | Час оплати |

Індекси:
- `idx_fines_unpaid` на `loan_id WHERE paid_at IS NULL` - перевірка боргів перед видачею.

## Тригери

Функція `set_updated_at()` і тригери `trg_books_updated_at`,
`trg_book_copies_updated_at`, `trg_members_updated_at` оновлюють `updated_at`
при кожному UPDATE. Завдяки цьому поле лишається правильним, навіть якщо дані
змінюють вручну через DBeaver, а не через застосунок.

## Рішення щодо дизайну

### Чому така структура

- **Книга і примірник розділені.** ISBN, назва, автори описують видання, а
  видається конкретний фізичний примірник зі своїм інвентарним номером і станом.
  Якби це була одна таблиця, опис книги повторювався б для кожного примірника.
- **Тарифний план - окрема таблиця.** Ліміт книг і строк видачі залежать від
  плану, а не від читача. Якби ці поля лежали в `members`, виникла б транзитивна
  залежність `members.id -> plan -> max_active_loans`, що порушує 3НФ.
- **Статус "прострочено" не зберігається.** Він обчислюється умовою
  `status = 'active' AND due_at < now()`. Збережене значення застарівало б
  щодня і вимагало б фонового оновлення.
- **Хто взяв книгу, видно через примірник.** У `loans` немає `book_id`:
  книга визначається через `copy_id -> book_copies.book_id`. Аналогічно штраф
  пов'язаний з читачем через видачу.

### Рівень нормалізації

Схема відповідає третій нормальній формі:

- **1НФ:** усі значення атомарні; списки авторів і жанрів винесені в
  окремі таблиці `book_authors` і `book_genres`, а не зберігаються рядком.
- **2НФ:** у таблицях зі складеним ключем (`book_authors`, `book_genres`)
  неключовий атрибут `author_order` залежить від усього ключа (порядок автора
  саме в цій книзі).
- **3НФ:** немає транзитивних залежностей неключових атрибутів від ключа.
  Атрибути плану винесені в `membership_plans`, атрибути видавництва - у
  `publishers`.

Окремо варто пояснити `reservations.book_id` разом із `copy_id`. Коли примірник
призначено, `book_id` формально можна вивести з `copy_id`. Але бронюють книгу,
а не примірник: доки бронювання в черзі, `copy_id` порожній, і `book_id` -
єдине, що описує запит читача. Щоб дані не могли розійтися, використано
складений зовнішній ключ `(copy_id, book_id) -> book_copies (id, book_id)`.

### Компроміси

- **М'яке видалення читачів.** На читачів посилаються видачі та штрафи, і ця
  історія потрібна для звітів. Тому читача не видаляють, а заповнюють
  `deleted_at`. Ціна - кожен запит до активних читачів повинен мати умову
  `deleted_at IS NULL`, а унікальність email довелося зробити частковим індексом.
- **Жорстке видалення книг дозволене лише без історії.** Книгу, яку додали
  помилково, можна видалити повністю (каскадно разом з примірниками і
  зв'язками). Якщо книгу хоч раз видавали, видалення зупиняє `ON DELETE RESTRICT`
  на `loans.copy_id`.
- **Стовпець `version` у `loans`.** Займає 4 байти на рядок, зате дозволяє
  виявляти конфлікти при продовженні без утримання блокувань.
- **Статуси як VARCHAR з CHECK, а не ENUM.** Додати нове значення в CHECK
  простіше, ніж змінювати тип ENUM, а в DBeaver значення видно як звичайний текст.
- **Імена обмежень задані явно.** Застосунок розпізнає за ім'ям, яке правило
  порушено, і показує зрозуміле повідомлення (див. `library/db.py`).

### Стратегія індексування

1. **Індекси на зовнішніх ключах.** PostgreSQL сам їх не створює, а без них
   повільні JOIN і перевірки `ON DELETE` для батьківських таблиць.
2. **Часткові індекси для "гарячих" підмножин.** Активних видач значно менше,
   ніж усіх, тому `idx_loans_member_active` і `idx_loans_due_active` маленькі
   і швидкі. Той самий прийом використано для черги бронювань і несплачених штрафів.
3. **Унікальні часткові індекси як бізнес-правила.** `uq_loans_active_copy`,
   `uq_reservations_open`, `uq_members_email_active` гарантують правила на рівні
   бази навіть при одночасних запитах.
4. **Триграмні GIN-індекси.** Пошук `ILIKE '%текст%'` не може використати
   звичайний B-tree, а `pg_trgm` дозволяє шукати за довільною частиною рядка.
5. **Індекс на `loans.loaned_at`** для аналітичних запитів за періодами
   (видно в EXPLAIN помісячного звіту: Index Scan using idx_loans_loaned_at).
