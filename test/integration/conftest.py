"""Спільні фікстури інтеграційних тестів.

Тести працюють зі справжнім PostgreSQL в окремій базі (за замовчуванням
library_test). На початку сесії схема перестворюється з міграцій, а перед
кожним тестом таблиці очищаються через TRUNCATE. Очищення саме перед тестом,
а не після, залишає дані впалого тесту в базі - їх зручно подивитися в DBeaver.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest
from factories import NOW
from sqlalchemy import Engine, text

from library.config import Settings
from library.db import SessionFactory, create_db_engine, create_session_factory
from library.migrate import apply_migrations, conninfo_from_settings
from library.services.analytics_service import AnalyticsService
from library.services.catalog_service import CatalogService
from library.services.circulation_service import CirculationService
from library.services.member_service import MemberService

# membership_plans не очищаються: це довідник із міграції 004.
TABLES_TO_CLEAN = (
    "fines",
    "reservations",
    "loans",
    "book_copies",
    "book_genres",
    "book_authors",
    "books",
    "authors",
    "genres",
    "publishers",
    "members",
)


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    db_name = os.getenv("TEST_DB_NAME", "library_test")
    if not db_name.endswith("_test"):
        pytest.exit(
            f"Інтеграційні тести очищають базу, тому запускаються лише на базі *_test, "
            f"а отримано '{db_name}'",
            returncode=2,
        )
    return Settings.from_env().with_database(db_name)


@pytest.fixture(scope="session")
def engine(test_settings: Settings) -> Iterator[Engine]:
    conninfo = conninfo_from_settings(test_settings)
    # Перестворюємо схему, щоб тести завжди перевіряли актуальні міграції.
    with psycopg.connect(conninfo, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        conn.execute("CREATE SCHEMA public")
    apply_migrations(conninfo)

    engine = create_db_engine(test_settings)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def session_factory(engine: Engine) -> SessionFactory:
    return create_session_factory(engine)


@pytest.fixture(autouse=True)
def clean_database(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES_TO_CLEAN)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def clock():
    return lambda: NOW


@pytest.fixture
def catalog_service(session_factory: SessionFactory, clock) -> CatalogService:
    return CatalogService(session_factory, clock)


@pytest.fixture
def circulation_service(session_factory: SessionFactory, clock) -> CirculationService:
    return CirculationService(session_factory, clock)


@pytest.fixture
def member_service(session_factory: SessionFactory, clock) -> MemberService:
    return MemberService(session_factory, clock)


@pytest.fixture
def analytics_service(session_factory: SessionFactory, clock) -> AnalyticsService:
    return AnalyticsService(session_factory, clock)
