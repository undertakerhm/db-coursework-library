# Бібліотека: облік книжкового фонду та видач

Курсова робота з дисципліни "Бази даних".

Backend-застосунок для невеликої бібліотеки. Він веде каталог книг і їхніх
фізичних примірників, реєструє читачів з різними тарифними планами, видає і
приймає книги, нараховує пеню за прострочення, підтримує чергу бронювань і
будує аналітичні звіти для керівництва.

## Виконавець

Плескач Арсен Олександрович, група ІМ-53 (індивідуальна робота).

## Технологічний стек

| Що | Чим |
|----|-----|
| СУБД | PostgreSQL 16 |
| Мова | Python 3.12 |
| ORM | SQLAlchemy 2.0 (драйвер psycopg 3) |
| HTTP API | FastAPI + Uvicorn |
| Тести | pytest, pytest-cov |
| Контейнеризація | Docker Compose |
| Клієнт БД | DBeaver (перегляд даних, ER-діаграма, ручні запити) |

## Відповідність вимогам

| Вимога | Де реалізовано |
|--------|----------------|
| 5-7+ пов'язаних таблиць, 3НФ | 12 таблиць, [docs/schema.md](docs/schema.md) |
| PK, FK, UNIQUE, CHECK, індекси | [migrations/001_initial_schema.sql](migrations/001_initial_schema.sql), [migrations/002_add_indexes.sql](migrations/002_add_indexes.sql) |
| Сценарій створення кількох сутностей у транзакції | `CatalogService.add_book` (книга + видавництво + автори + жанри + примірники), `CirculationService.checkout` (видача кількох книг) |
| Сценарій оновлення з блокуванням | `CirculationService.return_loan` (песимістичне), `CirculationService.extend_loan` (оптимістичне), `MemberService.pay_fine` (умовний UPDATE) |
| Сценарій видалення | `CatalogService.delete_book` (жорстке, каскадне), `MemberService.deactivate_member` (м'яке) |
| Прості SELECT (WHERE, JOIN, ORDER BY, LIMIT/OFFSET) | пошук книг, книги на руках, прострочені видачі, активні читачі - [docs/queries.md](docs/queries.md) |
| Аналітичні запити (агрегати, HAVING, 3+ JOIN, CTE, віконні функції) | 3 запити в `analytics_repository.py`, пояснення в [docs/queries.md](docs/queries.md) |
| Тести: інтеграційні, модульні, сценарії збою, відкат транзакцій, гонки | каталог [test/](test) |
| Docker Compose з PostgreSQL, змінними середовища, volume | [docker-compose.yml](docker-compose.yml) |
| Міграції | [migrations/](migrations), `python -m library.migrate` |
| Демо-дані | [seed/demo_data.sql](seed/demo_data.sql) |

Як вирішено одночасний доступ до даних і де які блокування, описано в
[docs/architecture.md](docs/architecture.md).

## Налаштування та запуск

Потрібні лише Docker і Docker Compose (Docker Desktop на Windows/macOS).

1. Клонуйте репозиторій:

   ```bash
   git clone <посилання на репозиторій>
   cd db-coursework-library
   ```

2. (Необов'язково) створіть `.env` з налаштуваннями. Без нього
   використовуються значення за замовчуванням:

   ```bash
   cp .env.example .env
   ```

3. Запустіть сервіси:

   ```bash
   docker compose up -d --build
   ```

   При першому старті контейнер застосунку застосує міграції і заповнить
   порожню базу демонстраційними даними. Перевірити, що все піднялося:

   ```bash
   docker compose ps
   docker compose logs app
   ```

4. Відкрийте документацію API (Swagger): http://localhost:8000/docs

Зупинити: `docker compose down`. Видалити разом з даними (база створиться
заново при наступному запуску): `docker compose down -v`.

| Сервіс | Адреса на вашому комп'ютері |
|--------|-----------------------------|
| API | http://localhost:8000 |
| PostgreSQL | localhost:5433 (база `library`, користувач і пароль `library`) |

Порт PostgreSQL на хості за замовчуванням 5433, а не 5432, щоб не
конфліктувати з локально встановленим PostgreSQL. Змінити можна в `.env`
(`DB_PORT_ON_HOST`).

## Запуск тестів

Тести працюють з окремою базою `library_test`, яку створює init-скрипт
контейнера PostgreSQL. Робочі дані тести не чіпають.

Запустити всі тести:

```bash
docker compose run --rm tests
```

Запустити конкретний файл або тест:

```bash
docker compose run --rm tests pytest test/integration/test_checkout.py -v
docker compose run --rm tests pytest test/integration/test_concurrency.py -k last_copy -v
```

Лише модульні тести (без бази):

```bash
docker compose run --rm tests pytest test/unit
```

Покриття коду:

```bash
docker compose run --rm tests pytest --cov=library --cov-report=term-missing
```

Якщо тести падають з помилкою підключення до `library_test`, найімовірніше,
том з даними створено до появи init-скрипта. Тоді допоможе
`docker compose down -v` і повторний запуск.

### Запуск без Docker

Якщо PostgreSQL 16 встановлено локально:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

# змінні підключення (Windows PowerShell: $env:DB_PORT="5432")
export PYTHONPATH=src DB_HOST=localhost DB_PORT=5432 DB_USER=postgres DB_PASSWORD=<пароль>

python -m library.migrate --seed
uvicorn library.api.main:create_app --factory --reload
pytest                            # потрібна база library_test
```

## Робота з базою через DBeaver

1. Database -> New Database Connection -> PostgreSQL.
2. Параметри: Host `localhost`, Port `5433`, Database `library`,
   Username `library`, Password `library`. Якщо DBeaver запропонує
   завантажити драйвер, погодьтеся.
3. ER-діаграма: розгорніть `library` -> `Schemas` -> `public`, правий клік ->
   View Diagram. Коментарі до таблиць (`COMMENT ON TABLE`) видно на вкладці
   Properties.
4. Аналітичні запити: скопіюйте SQL з [docs/queries.md](docs/queries.md) у
   SQL-редактор (F3). DBeaver сам запитає значення параметрів `:date_from`,
   `:date_to` тощо.
5. Демо-дані вручну: відкрийте `seed/demo_data.sql` і виконайте як скрипт
   (Alt+X). Скрипт розрахований на порожню базу після міграцій.

## Структура проєкту

```
db-coursework-library/
├── docker-compose.yml        # PostgreSQL, застосунок, сервіс для тестів
├── Dockerfile                # образ застосунку (той самий для тестів)
├── .env.example              # приклад змінних середовища
├── requirements.txt          # залежності застосунку
├── requirements-dev.txt      # + залежності для тестів
├── docker/postgres/init/     # створення тестової бази при ініціалізації
├── migrations/               # SQL-міграції (001 схема, 002 індекси, ...)
├── seed/demo_data.sql        # демонстраційні дані
├── docs/
│   ├── schema.md             # опис схеми, ER-діаграма, рішення щодо дизайну
│   ├── queries.md            # усі запити з поясненнями
│   ├── architecture.md       # шари, транзакції, блокування
│   ├── erd.mmd / erd.png     # ER-діаграма
├── src/library/
│   ├── models/               # ORM-моделі SQLAlchemy
│   ├── repositories/         # запити до бази (без бізнес-правил)
│   ├── services/             # бізнес-логіка і межі транзакцій
│   ├── api/                  # HTTP API (FastAPI)
│   ├── validators.py         # перевірка вхідних даних
│   ├── policies.py           # правила строків і штрафів
│   ├── db.py                 # підключення, transaction(), обробка помилок БД
│   └── migrate.py            # застосування міграцій
└── test/
    ├── unit/                 # модульні тести без бази
    └── integration/          # тести з реальним PostgreSQL
```

Код організовано за шарами: API -> сервіси -> репозиторії -> моделі.
Бізнес-логіка (сервіси) відокремлена від доступу до даних (репозиторії).

## Приклади використання API

Найзручніше пробувати запити в Swagger (http://localhost:8000/docs). Нижче ті
самі запити через curl (у Windows PowerShell пишіть `curl.exe`).

Пошук книг:

```bash
curl "http://localhost:8000/books?q=жадан&limit=5"
```

Додати книгу з новим автором і трьома примірниками:

```bash
curl -X POST http://localhost:8000/books -H "Content-Type: application/json" -d '{
  "isbn": "978-617-000-999-9",
  "title": "Місто",
  "publication_year": 2021,
  "page_count": 320,
  "publisher_name": "Віхола",
  "new_authors": [{"first_name": "Валер'\''ян", "last_name": "Підмогильний"}],
  "genre_ids": [1],
  "copies_count": 3
}'
```

Зареєструвати читача і видати йому дві книги. У демо-даних 36 читачів, тому
новий читач отримає id 37. Id книг візьміть з результату пошуку `/books`
(поле `available_copies` має бути більше 0):

```bash
curl -X POST http://localhost:8000/members -H "Content-Type: application/json" \
     -d '{"first_name": "Ірина", "last_name": "Бондаренко", "email": "iryna@example.com", "plan_code": "student"}'

curl -X POST http://localhost:8000/loans/checkout -H "Content-Type: application/json" \
     -d '{"member_id": 37, "book_ids": [1, 3]}'
```

Продовжити видачу і повернути книгу. Id видачі та її версію (`version`)
повертає попередній запит:

```bash
curl -X POST http://localhost:8000/loans/<id>/extend -H "Content-Type: application/json" -d '{"expected_version": 1}'
curl -X POST http://localhost:8000/loans/<id>/return -H "Content-Type: application/json" -d '{"condition": "good"}'
```

Звіти:

```bash
curl "http://localhost:8000/reports/top-books?date_from=2026-01-01&date_to=2026-12-31&top_n=3"
curl "http://localhost:8000/reports/monthly-trends?date_from=2026-01-01&date_to=2026-12-31"
curl "http://localhost:8000/reports/member-segments?date_from=2026-01-01&date_to=2026-12-31&min_loans=5"
curl "http://localhost:8000/loans/overdue"
```

Помилки повертаються у форматі JSON з відповідним HTTP-статусом:

```json
{"error": "BookUnavailableError", "message": "Немає вільних примірників книги 'Інтернат'"}
```

| Статус | Коли |
|--------|------|
| 404 | запис не знайдено |
| 409 | конфлікт: дублікат, немає примірників, ліміт, борги, застаріла версія |
| 422 | некоректні вхідні дані |

## Список маршрутів

| Метод | Шлях | Що робить |
|-------|------|-----------|
| GET | `/health` | перевірка з'єднання з базою |
| GET | `/books` | пошук книг (`q`, `genre_id`, `limit`, `offset`) |
| GET | `/books/{id}` | картка книги з авторами, жанрами, примірниками |
| POST | `/books` | надходження нової книги |
| DELETE | `/books/{id}` | жорстке видалення книги без історії видач |
| GET | `/members` | активні читачі (`plan`, `limit`, `offset`) |
| POST | `/members` | реєстрація читача |
| GET | `/members/{id}` | картка читача (зокрема деактивованого) |
| DELETE | `/members/{id}` | закриття абонемента (м'яке видалення) |
| GET | `/members/{id}/loans` | книги на руках у читача |
| POST | `/fines/{id}/pay` | оплата штрафу |
| POST | `/loans/checkout` | видача кількох книг |
| GET | `/loans/overdue` | прострочені видачі |
| POST | `/loans/{id}/return` | повернення книги |
| POST | `/loans/{id}/extend` | продовження терміну |
| POST | `/reservations` | бронювання книги |
| GET | `/reports/top-books` | топ книг у жанрах |
| GET | `/reports/monthly-trends` | помісячна динаміка видач |
| GET | `/reports/member-segments` | сегментація читачів |
