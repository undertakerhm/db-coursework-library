"""Сценарій створення: видача кількох книг читачу в одній транзакції."""

from datetime import timedelta

import pytest
from factories import (
    NOW,
    count_rows,
    create_book,
    create_fine,
    create_loan,
    create_member,
)
from sqlalchemy import select

from library.errors import (
    BookUnavailableError,
    InvalidStateError,
    LoanLimitExceededError,
    NotFoundError,
    UnpaidFinesError,
    ValidationError,
)
from library.models import BookCopy, Loan, Member


def copy_statuses(session_factory, copy_ids):
    with session_factory() as session:
        rows = session.execute(select(BookCopy.id, BookCopy.status).where(BookCopy.id.in_(copy_ids)))
        return dict(rows.all())


def test_checkout_creates_loans_and_updates_copies(circulation_service, session_factory):
    member = create_member(session_factory, plan="standard")
    first = create_book(session_factory, title="Інтернат", copies=2)
    second = create_book(session_factory, title="Ворошиловград", copies=1)

    result = circulation_service.checkout(member, [first.id, second.id])

    assert result.member_id == member
    assert [loan.book_title for loan in result.loans] == ["Інтернат", "Ворошиловград"]
    for loan in result.loans:
        assert loan.status == "active"
        assert loan.loaned_at == NOW
        assert loan.due_at == NOW + timedelta(days=21)  # строк стандартного плану
        assert loan.version == 1

    # Видано перший за порядком примірник, другий лишився на полиці.
    assert result.loans[0].copy_id == first.copy_ids[0]
    assert copy_statuses(session_factory, first.copy_ids + second.copy_ids) == {
        first.copy_ids[0]: "on_loan",
        first.copy_ids[1]: "available",
        second.copy_ids[0]: "on_loan",
    }
    assert count_rows(session_factory, Loan) == 2


def test_loan_period_depends_on_plan(circulation_service, session_factory):
    student = create_member(session_factory, plan="student")
    book = create_book(session_factory)

    loan = circulation_service.checkout(student, [book.id]).loans[0]

    assert loan.due_at == NOW + timedelta(days=30)


def test_checkout_is_all_or_nothing(circulation_service, session_factory):
    reader = create_member(session_factory)
    other = create_member(session_factory)
    available = create_book(session_factory, title="Доступна")
    busy = create_book(session_factory, title="Зайнята")
    create_loan(session_factory, member_id=other, copy_id=busy.copy_ids[0], loaned_at=NOW - timedelta(days=1))

    with pytest.raises(BookUnavailableError, match="Зайнята"):
        circulation_service.checkout(reader, [available.id, busy.id])

    # Примірник першої книги встиг отримати статус on_loan, але ROLLBACK це скасував.
    assert copy_statuses(session_factory, available.copy_ids) == {available.copy_ids[0]: "available"}
    assert count_rows(session_factory, Loan) == 1  # лише видача іншому читачу


def test_loan_limit_of_plan_is_enforced(circulation_service, session_factory):
    member = create_member(session_factory, plan="standard")  # ліміт 5 книг
    for index in range(4):
        book = create_book(session_factory, title=f"Книга {index}")
        create_loan(session_factory, member_id=member, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=1))
    new_books = [create_book(session_factory, title=f"Нова {i}").id for i in range(2)]

    with pytest.raises(LoanLimitExceededError, match="не більше 5"):
        circulation_service.checkout(member, new_books)

    circulation_service.checkout(member, new_books[:1])  # п'ята книга ще можна


def test_unpaid_fines_block_checkout(circulation_service, session_factory):
    member = create_member(session_factory)
    old_book = create_book(session_factory)
    loan = create_loan(
        session_factory,
        member_id=member,
        copy_id=old_book.copy_ids[0],
        loaned_at=NOW - timedelta(days=40),
        returned_at=NOW - timedelta(days=10),
    )
    create_fine(session_factory, loan_id=loan, paid=False)
    book = create_book(session_factory)

    with pytest.raises(UnpaidFinesError, match="10.00"):
        circulation_service.checkout(member, [book.id])


def test_paid_fines_do_not_block_checkout(circulation_service, session_factory):
    member = create_member(session_factory)
    old_book = create_book(session_factory)
    loan = create_loan(
        session_factory,
        member_id=member,
        copy_id=old_book.copy_ids[0],
        loaned_at=NOW - timedelta(days=40),
        returned_at=NOW - timedelta(days=10),
    )
    create_fine(session_factory, loan_id=loan, paid=True)
    book = create_book(session_factory)

    assert len(circulation_service.checkout(member, [book.id]).loans) == 1


def test_overdue_loan_blocks_checkout(circulation_service, session_factory):
    member = create_member(session_factory)
    old_book = create_book(session_factory)
    create_loan(
        session_factory,
        member_id=member,
        copy_id=old_book.copy_ids[0],
        loaned_at=NOW - timedelta(days=30),
        due_at=NOW - timedelta(days=2),
    )
    book = create_book(session_factory)

    with pytest.raises(InvalidStateError, match="прострочені"):
        circulation_service.checkout(member, [book.id])


def test_deactivated_member_cannot_borrow(circulation_service, session_factory):
    member_id = create_member(session_factory)
    with session_factory.begin() as session:
        session.get(Member, member_id).deleted_at = NOW - timedelta(days=1)
    book = create_book(session_factory)

    with pytest.raises(InvalidStateError, match="закрито"):
        circulation_service.checkout(member_id, [book.id])


def test_member_cannot_take_second_copy_of_same_book(circulation_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory, copies=2)
    circulation_service.checkout(member, [book.id])

    with pytest.raises(InvalidStateError, match="уже має"):
        circulation_service.checkout(member, [book.id])


def test_unknown_member_and_book(circulation_service, session_factory):
    book = create_book(session_factory)
    member = create_member(session_factory)

    with pytest.raises(NotFoundError, match="Читача"):
        circulation_service.checkout(999, [book.id])
    with pytest.raises(NotFoundError, match="Книгу"):
        circulation_service.checkout(member, [book.id, 999])
    assert count_rows(session_factory, Loan) == 0


@pytest.mark.parametrize("book_ids", [[], [1, 1], list(range(1, 12))])
def test_invalid_book_list(circulation_service, book_ids):
    with pytest.raises(ValidationError):
        circulation_service.checkout(1, book_ids)
