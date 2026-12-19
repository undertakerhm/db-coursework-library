"""Сценарій оновлення з песимістичним блокуванням: повернення книги."""

from datetime import timedelta
from decimal import Decimal

import pytest
from factories import NOW, create_book, create_loan, create_member, create_reservation
from sqlalchemy import select

from library.errors import InvalidStateError, NotFoundError, ValidationError
from library.models import BookCopy, Fine, Loan, Reservation


def test_on_time_return_closes_loan_without_fines(circulation_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory, member_id=member, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=10)
    )

    result = circulation_service.return_loan(loan_id)

    assert result.loan.status == "returned"
    assert result.loan.returned_at == NOW
    assert result.loan.version == 2  # кожне оновлення збільшує версію
    assert result.fines == []
    assert result.copy_status == "available"
    assert result.reserved_for_member_id is None
    with session_factory() as session:
        assert session.get(BookCopy, book.copy_ids[0]).status == "available"


def test_late_return_creates_fine_per_started_day(circulation_service, session_factory):
    member = create_member(session_factory, plan="standard")  # 5 грн за день
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory,
        member_id=member,
        copy_id=book.copy_ids[0],
        loaned_at=NOW - timedelta(days=25),
        due_at=NOW - timedelta(days=3, hours=2),
    )

    result = circulation_service.return_loan(loan_id)

    assert [(fine.reason, fine.amount) for fine in result.fines] == [("late_return", Decimal("20.00"))]
    with session_factory() as session:
        stored = session.scalars(select(Fine).where(Fine.loan_id == loan_id)).one()
        assert stored.amount == Decimal("20.00")
        assert stored.paid_at is None


def test_damaged_copy_gets_damage_fine_and_new_condition(circulation_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory, price=Decimal("200.00"))
    loan_id = create_loan(
        session_factory, member_id=member, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=5)
    )

    result = circulation_service.return_loan(loan_id, condition="damaged")

    assert [(fine.reason, fine.amount) for fine in result.fines] == [("damage", Decimal("60.00"))]
    with session_factory() as session:
        assert session.get(BookCopy, book.copy_ids[0]).condition == "damaged"


def test_returned_copy_goes_to_first_reservation_in_queue(circulation_service, session_factory):
    owner = create_member(session_factory)
    first_in_queue = create_member(session_factory)
    second_in_queue = create_member(session_factory)
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory, member_id=owner, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=7)
    )
    create_reservation(
        session_factory, book_id=book.id, member_id=second_in_queue, created_at=NOW - timedelta(days=1)
    )
    first_reservation = create_reservation(
        session_factory, book_id=book.id, member_id=first_in_queue, created_at=NOW - timedelta(days=3)
    )

    result = circulation_service.return_loan(loan_id)

    assert result.copy_status == "reserved"
    assert result.reserved_for_member_id == first_in_queue
    with session_factory() as session:
        reservation = session.get(Reservation, first_reservation)
        assert reservation.status == "ready"
        assert reservation.copy_id == book.copy_ids[0]
        assert reservation.ready_until == NOW + timedelta(days=3)


def test_loan_cannot_be_returned_twice(circulation_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory, member_id=member, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=2)
    )
    circulation_service.return_loan(loan_id)

    with pytest.raises(InvalidStateError, match="вже закрито"):
        circulation_service.return_loan(loan_id)

    with session_factory() as session:
        assert session.get(Loan, loan_id).version == 2


def test_unknown_loan(circulation_service):
    with pytest.raises(NotFoundError):
        circulation_service.return_loan(31337)


def test_unknown_condition_is_rejected(circulation_service):
    with pytest.raises(ValidationError, match="стан"):
        circulation_service.return_loan(1, condition="broken")
