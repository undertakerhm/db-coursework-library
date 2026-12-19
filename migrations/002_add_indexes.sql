-- 002_add_indexes.sql
-- Індекси під конкретні запити застосунку. Для кожного вказано, навіщо він.
-- Унікальні індекси, які забезпечують цілісність даних, створені ще в 001.

-- Пошук книг за частиною назви або прізвища автора (ILIKE '%текст%').
-- Звичайний B-tree тут не допоможе, тому використано триграмний GIN-індекс.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX idx_books_title_trgm ON books USING gin (title gin_trgm_ops);
CREATE INDEX idx_authors_last_name_trgm ON authors USING gin (last_name gin_trgm_ops);

-- Індекси на зовнішніх ключах. PostgreSQL не створює їх автоматично,
-- а вони потрібні для JOIN і для перевірок ON DELETE.
CREATE INDEX idx_books_publisher_id ON books (publisher_id);
CREATE INDEX idx_book_authors_author_id ON book_authors (author_id);
CREATE INDEX idx_book_genres_genre_id ON book_genres (genre_id);
CREATE INDEX idx_members_plan_id ON members (plan_id);
CREATE INDEX idx_reservations_member_id ON reservations (member_id);

-- Пошук вільного примірника конкретної книги під час видачі.
CREATE INDEX idx_book_copies_book_status ON book_copies (book_id, status);

-- Поточні видачі читача (перевірка ліміту, список "на руках").
CREATE INDEX idx_loans_member_active ON loans (member_id) WHERE status = 'active';

-- Список прострочених видач: активні, відсортовані за терміном повернення.
CREATE INDEX idx_loans_due_active ON loans (due_at) WHERE status = 'active';

-- Аналітика за періодами (вибірка видач за діапазоном дат).
CREATE INDEX idx_loans_loaned_at ON loans (loaned_at);

-- Історія видач читача для аналітики по читачах.
CREATE INDEX idx_loans_member_loaned_at ON loans (member_id, loaned_at);

-- Перше бронювання в черзі на книгу.
CREATE INDEX idx_reservations_book_queue ON reservations (book_id, created_at)
    WHERE status = 'waiting';

-- Несплачені штрафи (перевірка перед видачею та деактивацією).
CREATE INDEX idx_fines_unpaid ON fines (loan_id) WHERE paid_at IS NULL;

-- Список активних читачів за алфавітом.
CREATE INDEX idx_members_name ON members (last_name, first_name) WHERE deleted_at IS NULL;
