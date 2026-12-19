"""Допоміжні функції для підготовки даних в інтеграційних тестах.

Вони пишуть у базу напряму через ORM, в обхід сервісів, щоб тест перевіряв
лише один сценарій, а не весь ланцюжок.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from itertools import count

from sqlalchemy import func, select

from library.db import SessionFactory
from library.models import (
    Author,
    Book,
    BookAuthor,
    BookCopy,
    Fine,
    Genre,
    Loan,
    Member,
    MembershipPlan,
    Publisher,
    Reservation,
)
from library.statuses import CopyCondition, CopyStatus, FineReason, LoanStatus, ReservationStatus
from library.validators import isbn13_check_digit

# Фіксований "поточний момент" для всіх інтеграційних тестів.
NOW = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)

_sequence = count(1)


@dataclass(frozen=True)
class CreatedBook:
    id: int
    copy_ids: list[int]


def make_isbn() -> str:
    core = f"978617{next(_sequence):06d}"
    return core + str(isbn13_check_digit(core))


def create_genre(session_factory: SessionFactory, name: str) -> int:
    with session_factory.begin() as session:
        genre = Genre(name=name)
        session.add(genre)
        session.flush()
        return genre.id


def create_author(
    session_factory: SessionFactory, first_name: str = "Тарас", last_name: str = "Шевченко"
) -> int:
    with session_factory.begin() as session:
        author = Author(first_name=first_name, last_name=last_name)
        session.add(author)
        session.flush()
        return author.id


def create_book(
    session_factory: SessionFactory,
    *,
    title: str = "Тестова книга",
    copies: int = 1,
    author_ids: list[int] | None = None,
    genre_ids: list[int] | None = None,
    price: Decimal | None = Decimal("200.00"),
    isbn: str | None = None,
) -> CreatedBook:
    with session_factory.begin() as session:
        publisher = session.scalars(
            select(Publisher).where(Publisher.name == "Тестове видавництво")
        ).first() or Publisher(name="Тестове видавництво", city="Київ")

        if author_ids:
            authors = list(session.scalars(select(Author).where(Author.id.in_(author_ids))))
        else:
            authors = [Author(first_name="Тестовий", last_name="Автор")]

        book = Book(
            isbn=isbn or make_isbn(),
            title=title,
            publisher=publisher,
            publication_year=2020,
            page_count=250,
            language="uk",
        )
        # Додаємо книгу в сесію одразу: запит жанрів нижче викликає autoflush,
        # і об'єкт поза сесією SQLAlchemy пропустив би з попередженням.
        session.add(book)
        book.author_links = [
            BookAuthor(author=author, author_order=position)
            for position, author in enumerate(authors, start=1)
        ]
        if genre_ids:
            book.genres = list(session.scalars(select(Genre).where(Genre.id.in_(genre_ids))))
        book.copies = [
            BookCopy(
                status=CopyStatus.AVAILABLE,
                condition=CopyCondition.GOOD,
                price=price,
                acquired_on=date(2025, 1, 10),
            )
            for _ in range(copies)
        ]
        session.flush()
        return CreatedBook(id=book.id, copy_ids=[copy.id for copy in book.copies])


def create_member(
    session_factory: SessionFactory,
    *,
    plan: str = "standard",
    first_name: str = "Олена",
    last_name: str = "Ковальчук",
    email: str | None = None,
    registered_at: datetime = NOW - timedelta(days=365),
) -> int:
    with session_factory.begin() as session:
        plan_id = session.scalars(
            select(MembershipPlan.id).where(MembershipPlan.code == plan)
        ).one()
        member = Member(
            first_name=first_name,
            last_name=last_name,
            email=email or f"reader{next(_sequence)}@example.com",
            plan_id=plan_id,
            registered_at=registered_at,
        )
        session.add(member)
        session.flush()
        return member.id


def create_loan(
    session_factory: SessionFactory,
    *,
    member_id: int,
    copy_id: int,
    loaned_at: datetime,
    due_at: datetime | None = None,
    returned_at: datetime | None = None,
) -> int:
    with session_factory.begin() as session:
        loan = Loan(
            member_id=member_id,
            copy_id=copy_id,
            loaned_at=loaned_at,
            due_at=due_at or loaned_at + timedelta(days=21),
            returned_at=returned_at,
            status=LoanStatus.RETURNED if returned_at else LoanStatus.ACTIVE,
        )
        session.add(loan)
        if returned_at is None:
            copy = session.get(BookCopy, copy_id)
            assert copy is not None
            copy.status = CopyStatus.ON_LOAN
        session.flush()
        return loan.id


def create_fine(
    session_factory: SessionFactory,
    *,
    loan_id: int,
    amount: Decimal = Decimal("10.00"),
    reason: str = FineReason.LATE_RETURN,
    issued_at: datetime = NOW - timedelta(days=5),
    paid: bool = False,
) -> int:
    with session_factory.begin() as session:
        fine = Fine(
            loan_id=loan_id,
            reason=reason,
            amount=amount,
            issued_at=issued_at,
            paid_at=issued_at + timedelta(days=1) if paid else None,
        )
        session.add(fine)
        session.flush()
        return fine.id


def create_reservation(
    session_factory: SessionFactory,
    *,
    book_id: int,
    member_id: int,
    created_at: datetime = NOW - timedelta(days=1),
) -> int:
    with session_factory.begin() as session:
        reservation = Reservation(
            book_id=book_id,
            member_id=member_id,
            status=ReservationStatus.WAITING,
            created_at=created_at,
        )
        session.add(reservation)
        session.flush()
        return reservation.id


def count_rows(session_factory: SessionFactory, model: type) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0
