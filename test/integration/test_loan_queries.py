"""Прості запити: книги на руках у читача та список прострочених видач."""

from datetime import timedelta

import pytest
from factories import NOW, create_book, create_loan, create_member

from library.errors import NotFoundError


def test_member_active_loans_sorted_by_due_date(circulation_service, session_factory):
    member = create_member(session_factory)
    later = create_book(session_factory, title="Пізніше")
    sooner = create_book(session_factory, title="Раніше")
    overdue = create_book(session_factory, title="Прострочена")
    returned = create_book(session_factory, title="Повернена")
    create_loan(session_factory, member_id=member, copy_id=later.copy_ids[0],
                loaned_at=NOW - timedelta(days=1), due_at=NOW + timedelta(days=20))
    create_loan(session_factory, member_id=member, copy_id=sooner.copy_ids[0],
                loaned_at=NOW - timedelta(days=10), due_at=NOW + timedelta(days=5))
    create_loan(session_factory, member_id=member, copy_id=overdue.copy_ids[0],
                loaned_at=NOW - timedelta(days=30), due_at=NOW - timedelta(days=2))
    create_loan(session_factory, member_id=member, copy_id=returned.copy_ids[0],
                loaned_at=NOW - timedelta(days=60), returned_at=NOW - timedelta(days=40))

    items = circulation_service.member_active_loans(member)

    assert [item.book_title for item in items] == ["Прострочена", "Раніше", "Пізніше"]
    assert [item.is_overdue for item in items] == [True, False, False]


def test_active_loans_of_unknown_member(circulation_service):
    with pytest.raises(NotFoundError):
        circulation_service.member_active_loans(777)


def test_overdue_loans_list(circulation_service, session_factory):
    first = create_member(session_factory, first_name="Андрій", last_name="Мельник")
    second = create_member(session_factory, first_name="Ірина", last_name="Бондаренко")
    books = [create_book(session_factory, title=f"Книга {i}") for i in range(4)]
    create_loan(session_factory, member_id=first, copy_id=books[0].copy_ids[0],
                loaned_at=NOW - timedelta(days=40), due_at=NOW - timedelta(days=19))
    create_loan(session_factory, member_id=second, copy_id=books[1].copy_ids[0],
                loaned_at=NOW - timedelta(days=25), due_at=NOW - timedelta(days=4, hours=1))
    # Не прострочена і вже повернена видачі до списку не потрапляють.
    create_loan(session_factory, member_id=second, copy_id=books[2].copy_ids[0],
                loaned_at=NOW - timedelta(days=3))
    create_loan(session_factory, member_id=first, copy_id=books[3].copy_ids[0],
                loaned_at=NOW - timedelta(days=50), due_at=NOW - timedelta(days=29),
                returned_at=NOW - timedelta(days=20))

    page = circulation_service.overdue_loans()

    assert page.total == 2
    assert [(item.member_name, item.days_overdue) for item in page.items] == [
        ("Андрій Мельник", 19),
        ("Ірина Бондаренко", 5),
    ]

    second_page = circulation_service.overdue_loans(limit=1, offset=1)
    assert second_page.total == 2
    assert [item.book_title for item in second_page.items] == ["Книга 1"]
