"""Сценарій оновлення з оптимістичним блокуванням: продовження терміну видачі."""

from datetime import timedelta

import pytest
from factories import NOW, create_book, create_loan, create_member, create_reservation

from library.errors import ConcurrentUpdateError, InvalidStateError
from library.models import Loan


@pytest.fixture
def active_loan(session_factory):
    member = create_member(session_factory, plan="standard")  # 21 день, 1 продовження
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory,
        member_id=member,
        copy_id=book.copy_ids[0],
        loaned_at=NOW - timedelta(days=10),
        due_at=NOW + timedelta(days=11),
    )
    return {"id": loan_id, "book_id": book.id}


def test_loan_is_extended_by_plan_period(circulation_service, active_loan):
    loan = circulation_service.extend_loan(active_loan["id"], expected_version=1)

    assert loan.due_at == NOW + timedelta(days=11 + 21)
    assert loan.renewals_count == 1
    assert loan.version == 2


def test_stale_version_is_rejected(circulation_service, session_factory, active_loan):
    circulation_service.extend_loan(active_loan["id"], expected_version=1)

    # Другий клієнт досі тримає версію 1 і не бачив першого продовження.
    with pytest.raises(ConcurrentUpdateError, match="застаріли"):
        circulation_service.extend_loan(active_loan["id"], expected_version=1)

    with session_factory() as session:
        loan = session.get(Loan, active_loan["id"])
        assert loan.renewals_count == 1
        assert loan.version == 2


def test_renewal_limit_of_plan(circulation_service, active_loan):
    circulation_service.extend_loan(active_loan["id"], expected_version=1)

    with pytest.raises(InvalidStateError, match="продовжень"):
        circulation_service.extend_loan(active_loan["id"], expected_version=2)


def test_overdue_loan_cannot_be_extended(circulation_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory,
        member_id=member,
        copy_id=book.copy_ids[0],
        loaned_at=NOW - timedelta(days=30),
        due_at=NOW - timedelta(days=1),
    )

    with pytest.raises(InvalidStateError, match="Прострочену"):
        circulation_service.extend_loan(loan_id, expected_version=1)


def test_book_with_queue_cannot_be_extended(circulation_service, session_factory, active_loan):
    waiting_member = create_member(session_factory)
    create_reservation(session_factory, book_id=active_loan["book_id"], member_id=waiting_member)

    with pytest.raises(InvalidStateError, match="чекають"):
        circulation_service.extend_loan(active_loan["id"], expected_version=1)


def test_returned_loan_cannot_be_extended(circulation_service, active_loan):
    circulation_service.return_loan(active_loan["id"])

    with pytest.raises(InvalidStateError, match="Повернену"):
        circulation_service.extend_loan(active_loan["id"], expected_version=2)
