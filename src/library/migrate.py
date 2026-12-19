"""Застосування SQL-міграцій із каталогу migrations/.

Міграції - це звичайні .sql файли з номером на початку назви. Застосовані
файли записуються в таблицю schema_migrations, тому повторний запуск
нічого не ламає: виконуються лише нові файли.

Запуск:
    python -m library.migrate           # лише міграції
    python -m library.migrate --seed    # міграції + демо-дані, якщо база порожня
"""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

import psycopg
from psycopg.conninfo import make_conninfo

from library.config import Settings

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = Path(os.getenv("MIGRATIONS_DIR", str(PROJECT_ROOT / "migrations")))
SEED_FILE = Path(os.getenv("SEED_FILE", str(PROJECT_ROOT / "seed" / "demo_data.sql")))

# Ідентифікатор для pg_advisory_lock. Якщо випадково запустити два
# контейнери застосунку одночасно, міграції все одно виконає лише один.
MIGRATION_LOCK_ID = 20261219

CREATE_MIGRATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     VARCHAR(255) PRIMARY KEY,
    applied_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
)
"""


def conninfo_from_settings(settings: Settings) -> str:
    return make_conninfo(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password,
    )


def apply_migrations(conninfo: str, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Застосовує нові міграції. Кожен файл виконується в окремій транзакції."""
    files = sorted(migrations_dir.glob("*.sql"))
    if not files:
        raise FileNotFoundError(f"У каталозі {migrations_dir} не знайдено жодної міграції")

    applied: list[str] = []
    with psycopg.connect(conninfo, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_ID,))
        try:
            conn.execute(CREATE_MIGRATIONS_TABLE)
            done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
            for path in files:
                if path.name in done:
                    continue
                log.info("Застосовую міграцію %s", path.name)
                # Якщо в файлі помилка, транзакція відкотиться повністю
                # і в schema_migrations нічого не запишеться.
                with conn.transaction():
                    conn.execute(path.read_text(encoding="utf-8"))
                    conn.execute(
                        "INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,)
                    )
                applied.append(path.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_ID,))
    return applied


def seed_demo_data(conninfo: str, seed_file: Path = SEED_FILE, *, force: bool = False) -> bool:
    """Заповнює базу демонстраційними даними. Повертає False, якщо дані вже є."""
    with psycopg.connect(conninfo, autocommit=True) as conn:
        row = conn.execute("SELECT EXISTS (SELECT 1 FROM books)").fetchone()
        if row is not None and row[0] and not force:
            return False
        with conn.transaction():
            conn.execute(seed_file.read_text(encoding="utf-8"))
    return True


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Застосування міграцій бази даних бібліотеки")
    parser.add_argument(
        "--seed",
        action="store_true",
        help="після міграцій заповнити порожню базу демонстраційними даними",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conninfo = conninfo_from_settings(Settings.from_env())

    applied = apply_migrations(conninfo)
    if applied:
        log.info("Застосовано міграцій: %d", len(applied))
    else:
        log.info("Схема актуальна, нових міграцій немає")

    if args.seed:
        if seed_demo_data(conninfo):
            log.info("Базу заповнено демонстраційними даними")
        else:
            log.info("У базі вже є дані, заповнення пропущено")


if __name__ == "__main__":
    main()
