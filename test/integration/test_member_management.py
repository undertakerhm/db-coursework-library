"""Читачі: реєстрація, список, м'яке видалення та оплата штрафів."""

from datetime import timedelta

import pytest
from factories import (
    NOW,
    count_rows,
    create_book,
    create_fine,
    create_loan,
    create_member,
    create_reservation,
)

from library.errors import (
    ConflictError,
    InvalidStateError,
    NotFoundError,
    UnpaidFinesError,
    ValidationError,
)
from library.models import Loan, Member, Reservation
from library.schemas import MemberCreate


def new_member(**overrides) -> MemberCreate:
    data = {
        "first_name": "Олена",
        "last_name": "Ковальчук",
        "email": "olena@example.com",
        "phone": "+38 (067) 123-45-67",
        "plan_code": "student",
    }
    data.update(overrides)
    return MemberCreate.model_validate(data)


class TestRegistration:
    def test_member_is_registered_with_generated_card_number(self, member_service):
        member = member_service.register_member(new_member(email="Olena@Example.com"))

        assert member.card_number.startswith("LIB-")
        assert member.email == "olena@example.com"
        assert member.phone == "+380671234567"
        assert member.plan_code == "student"
        assert member.registered_at == NOW
        assert member.is_active

    def test_duplicate_active_email_is_rejected(self, member_service, session_factory):
        member_service.register_member(new_member())
        with pytest.raises(ConflictError, match="email"):
            member_service.register_member(new_member(email="OLENA@example.com", first_name="Інша"))
        assert count_rows(session_factory, Member) == 1

    def test_unknown_plan(self, member_service):
        with pytest.raises(NotFoundError, match="vip"):
            member_service.register_member(new_member(plan_code="vip"))

    def test_invalid_email(self, member_service):
        with pytest.raises(ValidationError):
            member_service.register_member(new_member(email="не пошта"))


class TestDeactivation:
    def test_member_is_soft_deleted(self, member_service, session_factory):
        member_id = create_member(session_factory)
        book = create_book(session_factory)
        create_loan(
            session_factory,
            member_id=member_id,
            copy_id=book.copy_ids[0],
            loaned_at=NOW - timedelta(days=30),
            returned_at=NOW - timedelta(days=20),
        )

        result = member_service.deactivate_member(member_id)

        assert result.member.deleted_at == NOW
        assert not result.member.is_active
        # Рядок лишився в базі разом з історією видач.
        assert count_rows(session_factory, Member) == 1
        assert count_rows(session_factory, Loan) == 1
        assert member_service.get_member(member_id).deleted_at == NOW

    def test_deactivated_member_is_hidden_from_list(self, member_service, session_factory):
        active = create_member(session_factory, last_name="Активна")
        gone = create_member(session_factory, last_name="Видалена")
        member_service.deactivate_member(gone)

        page = member_service.list_members()

        assert [item.id for item in page.items] == [active]
        assert page.total == 1

    def test_email_can_be_reused_after_deactivation(self, member_service, session_factory):
        old_id = create_member(session_factory, email="taras@example.com")
        member_service.deactivate_member(old_id)

        new = member_service.register_member(new_member(email="taras@example.com"))

        assert new.id != old_id

    def test_member_with_books_cannot_be_deactivated(self, member_service, session_factory):
        member_id = create_member(session_factory)
        book = create_book(session_factory)
        create_loan(session_factory, member_id=member_id, copy_id=book.copy_ids[0],
                    loaned_at=NOW - timedelta(days=3))

        with pytest.raises(InvalidStateError, match="повернути"):
            member_service.deactivate_member(member_id)
        assert member_service.get_member(member_id).is_active

    def test_member_with_debt_cannot_be_deactivated(self, member_service, session_factory):
        member_id = create_member(session_factory)
        book = create_book(session_factory)
        loan = create_loan(session_factory, member_id=member_id, copy_id=book.copy_ids[0],
                           loaned_at=NOW - timedelta(days=40), returned_at=NOW - timedelta(days=5))
        create_fine(session_factory, loan_id=loan)

        with pytest.raises(UnpaidFinesError):
            member_service.deactivate_member(member_id)

    def test_cannot_deactivate_twice(self, member_service, session_factory):
        member_id = create_member(session_factory)
        member_service.deactivate_member(member_id)
        with pytest.raises(InvalidStateError, match="вже закрито"):
            member_service.deactivate_member(member_id)

    def test_held_copy_is_passed_to_next_in_queue(
        self, member_service, circulation_service, session_factory
    ):
        owner = create_member(session_factory)
        leaving = create_member(session_factory)
        next_in_queue = create_member(session_factory)
        book = create_book(session_factory)
        loan_id = create_loan(session_factory, member_id=owner, copy_id=book.copy_ids[0],
                              loaned_at=NOW - timedelta(days=4))
        leaving_reservation = create_reservation(
            session_factory, book_id=book.id, member_id=leaving, created_at=NOW - timedelta(days=3)
        )
        next_reservation = create_reservation(
            session_factory, book_id=book.id, member_id=next_in_queue, created_at=NOW - timedelta(days=2)
        )
        circulation_service.return_loan(loan_id)  # примірник відкладено для leaving

        result = member_service.deactivate_member(leaving)

        assert result.cancelled_reservations == 1
        with session_factory() as session:
            assert session.get(Reservation, leaving_reservation).status == "cancelled"
            moved = session.get(Reservation, next_reservation)
            assert moved.status == "ready"
            assert moved.copy_id == book.copy_ids[0]


class TestFines:
    def test_fine_is_paid_once(self, member_service, session_factory):
        member_id = create_member(session_factory)
        book = create_book(session_factory)
        loan = create_loan(session_factory, member_id=member_id, copy_id=book.copy_ids[0],
                           loaned_at=NOW - timedelta(days=40), returned_at=NOW - timedelta(days=5))
        fine_id = create_fine(session_factory, loan_id=loan)

        paid = member_service.pay_fine(fine_id)
        assert paid.paid_at == NOW

        with pytest.raises(InvalidStateError, match="сплачено"):
            member_service.pay_fine(fine_id)

        # Після оплати читача можна деактивувати.
        member_service.deactivate_member(member_id)

    def test_unknown_fine(self, member_service):
        with pytest.raises(NotFoundError):
            member_service.pay_fine(999)


class TestMemberList:
    def test_sorted_by_last_name_with_plan_filter_and_pagination(self, member_service, session_factory):
        create_member(session_factory, last_name="Шевчук", plan="student")
        create_member(session_factory, last_name="Бойко", plan="standard")
        create_member(session_factory, last_name="Ковальчук", plan="student")
        create_member(session_factory, last_name="Мельник", plan="student")

        students = member_service.list_members(plan_code="student")
        assert [item.full_name.split()[0] for item in students.items] == [
            "Ковальчук",
            "Мельник",
            "Шевчук",
        ]

        page = member_service.list_members(limit=2, offset=2)
        assert page.total == 4
        assert [item.full_name.split()[0] for item in page.items] == ["Мельник", "Шевчук"]
