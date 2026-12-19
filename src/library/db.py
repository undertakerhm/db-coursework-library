"""Підключення до бази, керування транзакціями та перетворення помилок драйвера."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TypeAlias

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from library.config import Settings
from library.errors import (
    ConcurrentUpdateError,
    ConflictError,
    InvalidStateError,
    LibraryError,
    NotFoundError,
    ValidationError,
)

SessionFactory: TypeAlias = sessionmaker[Session]

# Скільки мілісекунд транзакція чекає на заблокований рядок. Без обмеження
# запит міг би висіти нескінченно, якщо інша транзакція "застрягла".
LOCK_TIMEOUT_MS = 5000

# Відповідність імен обмежень із міграцій зрозумілим повідомленням.
_CONSTRAINT_ERRORS: dict[str, tuple[type[LibraryError], str]] = {
    "uq_books_isbn": (ConflictError, "Книга з таким ISBN уже є в каталозі"),
    "uq_publishers_name": (ConflictError, "Видавництво з такою назвою вже існує"),
    "uq_genres_name": (ConflictError, "Жанр з такою назвою вже існує"),
    "uq_members_email_active": (ConflictError, "Активний читач з таким email уже зареєстрований"),
    "uq_members_card_number": (ConflictError, "Читацький квиток з таким номером уже існує"),
    "uq_loans_active_copy": (
        ConcurrentUpdateError,
        "Цей примірник щойно видали іншому читачу, спробуйте ще раз",
    ),
    "uq_reservations_open": (ConflictError, "У читача вже є відкрите бронювання цієї книги"),
    "uq_fines_loan_reason": (ConflictError, "Такий штраф за цією видачею вже нараховано"),
    "fk_loans_copy": (
        InvalidStateError,
        "Примірники книги мають історію видач, тому книгу не можна видалити",
    ),
    "fk_books_publisher": (NotFoundError, "Видавництво не знайдено"),
    "fk_book_authors_author": (NotFoundError, "Автора не знайдено"),
    "fk_book_genres_genre": (NotFoundError, "Жанр не знайдено"),
    "fk_members_plan": (NotFoundError, "Тарифний план не знайдено"),
    "fk_loans_member": (NotFoundError, "Читача не знайдено"),
    "fk_reservations_book": (NotFoundError, "Книгу не знайдено"),
}

# SQLSTATE: lock_not_available, deadlock_detected, serialization_failure
_CONCURRENCY_SQLSTATES = {"55P03", "40P01", "40001"}


def build_url(settings: Settings) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password,
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )


def create_db_engine(settings: Settings | None = None, *, echo: bool = False) -> Engine:
    settings = settings or Settings.from_env()
    return create_engine(
        build_url(settings),
        echo=echo,
        pool_pre_ping=True,
        connect_args={"options": f"-c lock_timeout={LOCK_TIMEOUT_MS} -c timezone=UTC"},
    )


def create_session_factory(engine: Engine) -> SessionFactory:
    # expire_on_commit=False: після COMMIT об'єкти не "забуваються", і з них
    # можна зібрати відповідь уже поза транзакцією.
    return sessionmaker(bind=engine, expire_on_commit=False)


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _sqlstate(exc: OperationalError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


def translate_integrity_error(exc: IntegrityError) -> LibraryError:
    """Перетворює порушення обмеження бази на помилку предметної області."""
    constraint = _constraint_name(exc)
    if constraint in _CONSTRAINT_ERRORS:
        error_class, message = _CONSTRAINT_ERRORS[constraint]
        return error_class(message)
    if constraint and constraint.startswith("ck_"):
        return ValidationError(f"Дані порушують обмеження бази даних {constraint}")
    return LibraryError("Не вдалося зберегти дані: порушено цілісність бази даних")


@contextmanager
def transaction(session_factory: SessionFactory) -> Iterator[Session]:
    """Сесія в межах однієї транзакції.

    Якщо блок завершився без винятку - COMMIT, якщо з будь-яким винятком -
    ROLLBACK, тож часткових змін у базі не лишається. Помилки драйвера
    перетворюються на помилки предметної області.
    """
    try:
        with session_factory.begin() as session:
            yield session
    except IntegrityError as exc:
        raise translate_integrity_error(exc) from exc
    except StaleDataError as exc:
        raise ConcurrentUpdateError(
            "Запис уже змінено іншим запитом. Оновіть дані та повторіть спробу"
        ) from exc
    except OperationalError as exc:
        if _sqlstate(exc) in _CONCURRENCY_SQLSTATES:
            raise ConcurrentUpdateError(
                "Запис зараз змінює інша операція. Повторіть спробу трохи пізніше"
            ) from exc
        raise
