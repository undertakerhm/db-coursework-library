-- 001_initial_schema.sql
-- Початкова схема бази даних бібліотеки: каталог, читачі та облік видач.
-- Імена обмежень задані явно, щоб у коді можна було розпізнати, яке саме
-- правило порушено (наприклад, uq_books_isbn -> "книга з таким ISBN уже є").

-- Послідовності для людиночитних номерів (інвентарний номер примірника,
-- номер читацького квитка). Номери завжди шестизначні.
CREATE SEQUENCE inventory_number_seq START WITH 100001 MINVALUE 100001 MAXVALUE 999999;
CREATE SEQUENCE card_number_seq START WITH 100001 MINVALUE 100001 MAXVALUE 999999;

-- ---------------------------------------------------------------------------
-- Каталог
-- ---------------------------------------------------------------------------

CREATE TABLE publishers (
    id          INTEGER GENERATED ALWAYS AS IDENTITY,
    name        VARCHAR(200) NOT NULL,
    city        VARCHAR(100),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_publishers PRIMARY KEY (id),
    CONSTRAINT uq_publishers_name UNIQUE (name),
    CONSTRAINT ck_publishers_name_not_blank CHECK (btrim(name) <> '')
);

CREATE TABLE authors (
    id          INTEGER GENERATED ALWAYS AS IDENTITY,
    first_name  VARCHAR(100) NOT NULL,
    last_name   VARCHAR(100) NOT NULL,
    birth_year  SMALLINT,
    country     VARCHAR(100),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_authors PRIMARY KEY (id),
    CONSTRAINT ck_authors_first_name_not_blank CHECK (btrim(first_name) <> ''),
    CONSTRAINT ck_authors_last_name_not_blank CHECK (btrim(last_name) <> ''),
    CONSTRAINT ck_authors_birth_year CHECK (birth_year IS NULL OR birth_year BETWEEN 1000 AND 2100)
);

CREATE TABLE genres (
    id    INTEGER GENERATED ALWAYS AS IDENTITY,
    name  VARCHAR(100) NOT NULL,
    CONSTRAINT pk_genres PRIMARY KEY (id),
    CONSTRAINT uq_genres_name UNIQUE (name),
    CONSTRAINT ck_genres_name_not_blank CHECK (btrim(name) <> '')
);

CREATE TABLE books (
    id                INTEGER GENERATED ALWAYS AS IDENTITY,
    isbn              CHAR(13)     NOT NULL,
    title             VARCHAR(300) NOT NULL,
    publisher_id      INTEGER      NOT NULL,
    publication_year  SMALLINT     NOT NULL,
    page_count        SMALLINT     NOT NULL,
    language          CHAR(2)      NOT NULL DEFAULT 'uk',
    description       TEXT,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_books PRIMARY KEY (id),
    CONSTRAINT uq_books_isbn UNIQUE (isbn),
    CONSTRAINT fk_books_publisher FOREIGN KEY (publisher_id)
        REFERENCES publishers (id) ON DELETE RESTRICT,
    CONSTRAINT ck_books_isbn_format CHECK (isbn ~ '^97[89][0-9]{10}$'),
    CONSTRAINT ck_books_title_not_blank CHECK (btrim(title) <> ''),
    CONSTRAINT ck_books_publication_year CHECK (publication_year BETWEEN 1450 AND 2100),
    CONSTRAINT ck_books_page_count CHECK (page_count BETWEEN 1 AND 10000),
    CONSTRAINT ck_books_language CHECK (language ~ '^[a-z]{2}$')
);

-- Зв'язок "багато-до-багатьох" між книгами та авторами.
-- author_order зберігає порядок авторів на обкладинці.
CREATE TABLE book_authors (
    book_id       INTEGER  NOT NULL,
    author_id     INTEGER  NOT NULL,
    author_order  SMALLINT NOT NULL DEFAULT 1,
    CONSTRAINT pk_book_authors PRIMARY KEY (book_id, author_id),
    CONSTRAINT fk_book_authors_book FOREIGN KEY (book_id)
        REFERENCES books (id) ON DELETE CASCADE,
    CONSTRAINT fk_book_authors_author FOREIGN KEY (author_id)
        REFERENCES authors (id) ON DELETE RESTRICT,
    CONSTRAINT uq_book_authors_order UNIQUE (book_id, author_order),
    CONSTRAINT ck_book_authors_order CHECK (author_order BETWEEN 1 AND 20)
);

CREATE TABLE book_genres (
    book_id   INTEGER NOT NULL,
    genre_id  INTEGER NOT NULL,
    CONSTRAINT pk_book_genres PRIMARY KEY (book_id, genre_id),
    CONSTRAINT fk_book_genres_book FOREIGN KEY (book_id)
        REFERENCES books (id) ON DELETE CASCADE,
    CONSTRAINT fk_book_genres_genre FOREIGN KEY (genre_id)
        REFERENCES genres (id) ON DELETE RESTRICT
);

-- Фізичні примірники книги. Видається саме примірник, а не книга.
CREATE TABLE book_copies (
    id                INTEGER GENERATED ALWAYS AS IDENTITY,
    book_id           INTEGER      NOT NULL,
    inventory_number  VARCHAR(10)  NOT NULL DEFAULT ('INV-' || nextval('inventory_number_seq')),
    status            VARCHAR(12)  NOT NULL DEFAULT 'available',
    condition         VARCHAR(10)  NOT NULL DEFAULT 'new',
    price             NUMERIC(8, 2),
    acquired_on       DATE         NOT NULL DEFAULT CURRENT_DATE,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_book_copies PRIMARY KEY (id),
    CONSTRAINT uq_book_copies_inventory_number UNIQUE (inventory_number),
    -- Потрібен для складеного зовнішнього ключа з reservations (copy_id, book_id).
    CONSTRAINT uq_book_copies_id_book UNIQUE (id, book_id),
    CONSTRAINT fk_book_copies_book FOREIGN KEY (book_id)
        REFERENCES books (id) ON DELETE CASCADE,
    CONSTRAINT ck_book_copies_inventory_number CHECK (inventory_number ~ '^INV-[0-9]{6}$'),
    CONSTRAINT ck_book_copies_status
        CHECK (status IN ('available', 'on_loan', 'reserved', 'lost', 'written_off')),
    CONSTRAINT ck_book_copies_condition CHECK (condition IN ('new', 'good', 'worn', 'damaged')),
    CONSTRAINT ck_book_copies_price CHECK (price IS NULL OR price >= 0),
    CONSTRAINT ck_book_copies_acquired_on CHECK (acquired_on >= DATE '1900-01-01')
);

-- ---------------------------------------------------------------------------
-- Читачі
-- ---------------------------------------------------------------------------

-- Тарифні плани винесені в окрему таблицю: ліміт книг, строк видачі та
-- розмір пені залежать від плану, а не від конкретного читача (3НФ).
CREATE TABLE membership_plans (
    id                SMALLINT GENERATED ALWAYS AS IDENTITY,
    code              VARCHAR(20)  NOT NULL,
    name              VARCHAR(100) NOT NULL,
    max_active_loans  SMALLINT     NOT NULL,
    loan_period_days  SMALLINT     NOT NULL,
    max_renewals      SMALLINT     NOT NULL DEFAULT 1,
    daily_fine        NUMERIC(6, 2) NOT NULL,
    annual_fee        NUMERIC(8, 2) NOT NULL DEFAULT 0,
    CONSTRAINT pk_membership_plans PRIMARY KEY (id),
    CONSTRAINT uq_membership_plans_code UNIQUE (code),
    CONSTRAINT ck_membership_plans_code CHECK (code ~ '^[a-z_]{3,20}$'),
    CONSTRAINT ck_membership_plans_max_active_loans CHECK (max_active_loans BETWEEN 1 AND 30),
    CONSTRAINT ck_membership_plans_loan_period CHECK (loan_period_days BETWEEN 1 AND 90),
    CONSTRAINT ck_membership_plans_max_renewals CHECK (max_renewals BETWEEN 0 AND 5),
    CONSTRAINT ck_membership_plans_daily_fine CHECK (daily_fine >= 0),
    CONSTRAINT ck_membership_plans_annual_fee CHECK (annual_fee >= 0)
);

CREATE TABLE members (
    id             INTEGER GENERATED ALWAYS AS IDENTITY,
    card_number    VARCHAR(10)  NOT NULL DEFAULT ('LIB-' || nextval('card_number_seq')),
    first_name     VARCHAR(100) NOT NULL,
    last_name      VARCHAR(100) NOT NULL,
    email          VARCHAR(255) NOT NULL,
    phone          VARCHAR(16),
    birth_date     DATE,
    plan_id        SMALLINT     NOT NULL,
    registered_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    -- М'яке видалення: деактивований читач лишається в базі для звітності.
    deleted_at     TIMESTAMPTZ,
    CONSTRAINT pk_members PRIMARY KEY (id),
    CONSTRAINT uq_members_card_number UNIQUE (card_number),
    CONSTRAINT fk_members_plan FOREIGN KEY (plan_id)
        REFERENCES membership_plans (id) ON DELETE RESTRICT,
    CONSTRAINT ck_members_card_number CHECK (card_number ~ '^LIB-[0-9]{6}$'),
    CONSTRAINT ck_members_first_name_not_blank CHECK (btrim(first_name) <> ''),
    CONSTRAINT ck_members_last_name_not_blank CHECK (btrim(last_name) <> ''),
    CONSTRAINT ck_members_email CHECK (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    CONSTRAINT ck_members_phone CHECK (phone IS NULL OR phone ~ '^\+?[0-9]{10,15}$'),
    CONSTRAINT ck_members_birth_date CHECK (birth_date IS NULL OR birth_date >= DATE '1900-01-01'),
    CONSTRAINT ck_members_deleted_after_registered
        CHECK (deleted_at IS NULL OR deleted_at >= registered_at)
);

-- Email унікальний лише серед активних читачів: після деактивації людина
-- може зареєструватися повторно з тією самою адресою.
CREATE UNIQUE INDEX uq_members_email_active ON members (lower(email)) WHERE deleted_at IS NULL;

-- ---------------------------------------------------------------------------
-- Обіг книг
-- ---------------------------------------------------------------------------

CREATE TABLE loans (
    id              BIGINT GENERATED ALWAYS AS IDENTITY,
    copy_id         INTEGER     NOT NULL,
    member_id       INTEGER     NOT NULL,
    loaned_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    due_at          TIMESTAMPTZ NOT NULL,
    returned_at     TIMESTAMPTZ,
    status          VARCHAR(10) NOT NULL DEFAULT 'active',
    renewals_count  SMALLINT    NOT NULL DEFAULT 0,
    -- Лічильник версій для оптимістичного блокування (продовження видачі).
    version         INTEGER     NOT NULL DEFAULT 1,
    CONSTRAINT pk_loans PRIMARY KEY (id),
    -- RESTRICT: історію видач не можна втратити разом із примірником.
    CONSTRAINT fk_loans_copy FOREIGN KEY (copy_id)
        REFERENCES book_copies (id) ON DELETE RESTRICT,
    CONSTRAINT fk_loans_member FOREIGN KEY (member_id)
        REFERENCES members (id) ON DELETE RESTRICT,
    CONSTRAINT ck_loans_status CHECK (status IN ('active', 'returned')),
    CONSTRAINT ck_loans_due_after_loaned CHECK (due_at > loaned_at),
    CONSTRAINT ck_loans_returned_after_loaned CHECK (returned_at IS NULL OR returned_at >= loaned_at),
    CONSTRAINT ck_loans_status_matches_return CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CONSTRAINT ck_loans_renewals CHECK (renewals_count BETWEEN 0 AND 5),
    CONSTRAINT ck_loans_version CHECK (version >= 1)
);

-- Один примірник не може бути одночасно у двох активних видачах.
-- Це останній рубіж захисту, навіть якщо в коді щось піде не так.
CREATE UNIQUE INDEX uq_loans_active_copy ON loans (copy_id) WHERE status = 'active';

-- Черга бронювань на книгу. Коли примірник повертають, перше бронювання
-- в черзі переходить у статус 'ready' і за ним закріплюється примірник.
CREATE TABLE reservations (
    id           BIGINT GENERATED ALWAYS AS IDENTITY,
    book_id      INTEGER     NOT NULL,
    member_id    INTEGER     NOT NULL,
    status       VARCHAR(10) NOT NULL DEFAULT 'waiting',
    copy_id      INTEGER,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    ready_until  TIMESTAMPTZ,
    closed_at    TIMESTAMPTZ,
    CONSTRAINT pk_reservations PRIMARY KEY (id),
    CONSTRAINT fk_reservations_book FOREIGN KEY (book_id)
        REFERENCES books (id) ON DELETE CASCADE,
    CONSTRAINT fk_reservations_member FOREIGN KEY (member_id)
        REFERENCES members (id) ON DELETE CASCADE,
    -- Складений ключ гарантує, що закріплений примірник належить саме тій
    -- книзі, яку бронювали.
    CONSTRAINT fk_reservations_copy FOREIGN KEY (copy_id, book_id)
        REFERENCES book_copies (id, book_id),
    CONSTRAINT ck_reservations_status
        CHECK (status IN ('waiting', 'ready', 'fulfilled', 'cancelled')),
    CONSTRAINT ck_reservations_ready_has_copy
        CHECK (status <> 'ready' OR (copy_id IS NOT NULL AND ready_until IS NOT NULL)),
    CONSTRAINT ck_reservations_closed
        CHECK ((status IN ('waiting', 'ready')) = (closed_at IS NULL))
);

-- Читач не може мати два відкриті бронювання на одну книгу.
CREATE UNIQUE INDEX uq_reservations_open ON reservations (book_id, member_id)
    WHERE status IN ('waiting', 'ready');

CREATE TABLE fines (
    id         BIGINT GENERATED ALWAYS AS IDENTITY,
    loan_id    BIGINT        NOT NULL,
    reason     VARCHAR(12)   NOT NULL,
    amount     NUMERIC(8, 2) NOT NULL,
    issued_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    paid_at    TIMESTAMPTZ,
    CONSTRAINT pk_fines PRIMARY KEY (id),
    CONSTRAINT fk_fines_loan FOREIGN KEY (loan_id)
        REFERENCES loans (id) ON DELETE CASCADE,
    CONSTRAINT uq_fines_loan_reason UNIQUE (loan_id, reason),
    CONSTRAINT ck_fines_reason CHECK (reason IN ('late_return', 'damage')),
    CONSTRAINT ck_fines_amount CHECK (amount > 0),
    CONSTRAINT ck_fines_paid_after_issued CHECK (paid_at IS NULL OR paid_at >= issued_at)
);

-- Коментарі видно в DBeaver на вкладці властивостей таблиці.
COMMENT ON TABLE publishers IS 'Видавництва';
COMMENT ON TABLE authors IS 'Автори книг';
COMMENT ON TABLE genres IS 'Жанри';
COMMENT ON TABLE books IS 'Книги (бібліографічний опис видання)';
COMMENT ON TABLE book_authors IS 'Автори конкретної книги з порядком на обкладинці';
COMMENT ON TABLE book_genres IS 'Жанри конкретної книги';
COMMENT ON TABLE book_copies IS 'Фізичні примірники книг';
COMMENT ON TABLE membership_plans IS 'Тарифні плани читачів';
COMMENT ON TABLE members IS 'Читачі бібліотеки (м''яке видалення через deleted_at)';
COMMENT ON TABLE loans IS 'Видачі примірників читачам';
COMMENT ON TABLE reservations IS 'Черга бронювань на книги';
COMMENT ON TABLE fines IS 'Штрафи за прострочення та пошкодження';
