from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Row, exists, func, select
from sqlalchemy.orm import Session

from library.models import Book, BookCopy, Fine, Loan, Member
from library.statuses import CopyStatus, LoanStatus


def get_loan(session: Session, loan_id: int) -> Loan | None:
    return session.get(Loan, loan_id)


def get_loan_for_update(session: Session, loan_id: int) -> Loan | None:
    """SELECT ... FOR UPDATE: інша транзакція, яка спробує змінити цю видачу,
    чекатиме, поки поточна не завершиться."""
    stmt = select(Loan).where(Loan.id == loan_id).with_for_update()
    return session.scalars(stmt).first()


def get_copy_for_update(session: Session, copy_id: int) -> BookCopy | None:
    stmt = select(BookCopy).where(BookCopy.id == copy_id).with_for_update()
    return session.scalars(stmt).first()


def lock_available_copy(session: Session, book_id: int) -> BookCopy | None:
    """Бере перший вільний примірник книги і блокує його.

    SKIP LOCKED пропускає примірники, які саме зараз видає інша транзакція,
    тому дві одночасні видачі отримають різні примірники, а не чекатимуть
    одна одну і не візьмуть той самий.
    """
    stmt = (
        select(BookCopy)
        .where(BookCopy.book_id == book_id, BookCopy.status == CopyStatus.AVAILABLE)
        .order_by(BookCopy.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    return session.scalars(stmt).first()


def count_available_copies(session: Session, book_id: int) -> int:
    stmt = select(func.count(BookCopy.id)).where(
        BookCopy.book_id == book_id, BookCopy.status == CopyStatus.AVAILABLE
    )
    return session.scalar(stmt) or 0


def count_active_loans(session: Session, member_id: int) -> int:
    stmt = select(func.count(Loan.id)).where(
        Loan.member_id == member_id, Loan.status == LoanStatus.ACTIVE
    )
    return session.scalar(stmt) or 0


def has_overdue_loans(session: Session, member_id: int, now: datetime) -> bool:
    stmt = select(
        exists().where(
            Loan.member_id == member_id,
            Loan.status == LoanStatus.ACTIVE,
            Loan.due_at < now,
        )
    )
    return bool(session.scalar(stmt))


def member_has_book(session: Session, member_id: int, book_id: int) -> bool:
    """Чи є в читача на руках будь-який примірник цієї книги."""
    stmt = select(
        exists().where(
            Loan.member_id == member_id,
            Loan.status == LoanStatus.ACTIVE,
            Loan.copy_id == BookCopy.id,
            BookCopy.book_id == book_id,
        )
    )
    return bool(session.scalar(stmt))


def unpaid_fines_total(session: Session, member_id: int) -> Decimal:
    stmt = (
        select(func.coalesce(func.sum(Fine.amount), 0))
        .select_from(Fine)
        .join(Loan, Fine.loan_id == Loan.id)
        .where(Loan.member_id == member_id, Fine.paid_at.is_(None))
    )
    return Decimal(session.scalar(stmt) or 0)


def list_active_loans_for_member(session: Session, member_id: int) -> list[Row]:
    """Книги, які зараз на руках у читача, від найближчого терміну повернення."""
    stmt = (
        select(
            Loan.id.label("loan_id"),
            Book.title.label("book_title"),
            BookCopy.inventory_number,
            Loan.loaned_at,
            Loan.due_at,
            Loan.renewals_count,
            Loan.version,
        )
        .join(BookCopy, Loan.copy_id == BookCopy.id)
        .join(Book, BookCopy.book_id == Book.id)
        .where(Loan.member_id == member_id, Loan.status == LoanStatus.ACTIVE)
        .order_by(Loan.due_at, Loan.id)
    )
    return list(session.execute(stmt).all())


def list_overdue_loans(
    session: Session, *, now: datetime, limit: int, offset: int
) -> tuple[list[Row], int]:
    """Прострочені видачі для обдзвону боржників: найдавніші спочатку."""
    overdue = (Loan.status == LoanStatus.ACTIVE, Loan.due_at < now)

    total = session.scalar(select(func.count(Loan.id)).where(*overdue)) or 0
    stmt = (
        select(
            Loan.id.label("loan_id"),
            Member.id.label("member_id"),
            Member.card_number,
            Member.first_name,
            Member.last_name,
            Member.email,
            Book.title.label("book_title"),
            BookCopy.inventory_number,
            Loan.due_at,
        )
        .join(Member, Loan.member_id == Member.id)
        .join(BookCopy, Loan.copy_id == BookCopy.id)
        .join(Book, BookCopy.book_id == Book.id)
        .where(*overdue)
        .order_by(Loan.due_at, Loan.id)
        .limit(limit)
        .offset(offset)
    )
    return list(session.execute(stmt).all()), total
