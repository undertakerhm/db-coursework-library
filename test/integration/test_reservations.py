"""Бронювання: черга на книгу, відкладений примірник і його видача."""

from datetime import timedelta

import pytest
from factories import NOW, create_book, create_loan, create_member

from library.errors import BookUnavailableError, ConflictError, InvalidStateError
from library.models import Reservation


def test_full_reservation_flow(circulation_service, session_factory):
    owner = create_member(session_factory)
    waiting = create_member(session_factory)
    stranger = create_member(session_factory)
    book = create_book(session_factory, title="Тигролови")
    loan_id = create_loan(
        session_factory, member_id=owner, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=5)
    )

    reservation = circulation_service.reserve_book(waiting, book.id)
    assert reservation.status == "waiting"

    circulation_service.return_loan(loan_id)

    # Примірник відкладено для першого в черзі, іншим його не видадуть.
    with pytest.raises(BookUnavailableError):
        circulation_service.checkout(stranger, [book.id])

    loan = circulation_service.checkout(waiting, [book.id]).loans[0]
    assert loan.copy_id == book.copy_ids[0]
    with session_factory() as session:
        stored = session.get(Reservation, reservation.id)
        assert stored.status == "fulfilled"
        assert stored.closed_at == NOW


def test_cannot_reserve_available_book(circulation_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory)

    with pytest.raises(InvalidStateError, match="наявності"):
        circulation_service.reserve_book(member, book.id)


def test_cannot_reserve_same_book_twice(circulation_service, session_factory):
    owner = create_member(session_factory)
    member = create_member(session_factory)
    book = create_book(session_factory)
    create_loan(session_factory, member_id=owner, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=1))

    circulation_service.reserve_book(member, book.id)
    with pytest.raises(ConflictError):
        circulation_service.reserve_book(member, book.id)
