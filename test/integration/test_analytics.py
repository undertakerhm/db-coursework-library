"""Аналітичні запити: перевіряємо точні значення на заздалегідь відомому наборі даних.

Набір даних (2026 рік, якщо не сказано інше):
  Січень:  книга А x3 (m1 двічі, m2), книга Б x1 (m1) - усе вчасно, по 10 днів
  Лютий:   видач немає
  Березень: А x1 (m2), Б x2 (m3), Г x2 (m1, m2) - вчасно, по 10 днів;
           В x1 (m3) - із запізненням, тримав 11 днів при строку 7, штраф 20 грн
  Грудень 2025: В x1 (m3) - поза періодом звіту
  Деактивований читач m4 має видачу в березні, але в сегментацію не потрапляє.
Жанри: А, Б, В - "Роман"; Г - "Детектив".
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from factories import create_book, create_fine, create_genre, create_loan, create_member

from library.errors import ValidationError
from library.models import Member

PERIOD = {"date_from": date(2026, 1, 1), "date_to": date(2026, 3, 31)}


@pytest.fixture
def history(session_factory):
    novel = create_genre(session_factory, "Роман")
    detective = create_genre(session_factory, "Детектив")
    books = {
        "А": create_book(session_factory, title="Роман А", copies=3, genre_ids=[novel]),
        "Б": create_book(session_factory, title="Роман Б", copies=3, genre_ids=[novel]),
        "В": create_book(session_factory, title="Роман В", copies=3, genre_ids=[novel]),
        "Г": create_book(session_factory, title="Детектив Г", copies=3, genre_ids=[detective]),
    }
    members = {
        "m1": create_member(session_factory, first_name="Перший", last_name="Читач"),
        "m2": create_member(session_factory, first_name="Другий", last_name="Читач", plan="student"),
        "m3": create_member(session_factory, first_name="Третій", last_name="Читач", plan="premium"),
        "m4": create_member(session_factory, first_name="Колишній", last_name="Читач"),
    }
    copy_cursor = {key: 0 for key in books}

    def loan(member: str, book: str, start: date, days_held: int = 10, period: int = 21) -> int:
        copies = books[book].copy_ids
        copy_id = copies[copy_cursor[book] % len(copies)]
        copy_cursor[book] += 1
        loaned_at = datetime(start.year, start.month, start.day, 10, 0, tzinfo=timezone.utc)
        return create_loan(
            session_factory,
            member_id=members[member],
            copy_id=copy_id,
            loaned_at=loaned_at,
            due_at=loaned_at + timedelta(days=period),
            returned_at=loaned_at + timedelta(days=days_held),
        )

    for member in ("m1", "m1", "m2"):
        loan(member, "А", date(2026, 1, 10))
    loan("m1", "Б", date(2026, 1, 12))

    loan("m2", "А", date(2026, 3, 5))
    loan("m3", "Б", date(2026, 3, 5))
    loan("m3", "Б", date(2026, 3, 6))
    loan("m1", "Г", date(2026, 3, 5))
    loan("m2", "Г", date(2026, 3, 6))
    late = loan("m3", "В", date(2026, 3, 1), days_held=11, period=7)
    create_fine(session_factory, loan_id=late, amount=Decimal("20.00"), paid=True,
                issued_at=datetime(2026, 3, 12, 10, 0, tzinfo=timezone.utc))

    loan("m3", "В", date(2025, 12, 10))  # поза періодом

    loan("m4", "Г", date(2026, 3, 2))
    with session_factory.begin() as session:
        session.get(Member, members["m4"]).deleted_at = datetime(2026, 4, 1, tzinfo=timezone.utc)

    return {"books": books, "members": members}


def test_top_books_by_genre(analytics_service, history):
    rows = analytics_service.top_books_by_genre(**PERIOD, top_n=2)

    assert [(r.genre, r.rank_in_genre, r.title, r.loans_count, r.share_of_genre_pct) for r in rows] == [
        ("Детектив", 1, "Детектив Г", 3, Decimal("100.0")),
        ("Роман", 1, "Роман А", 4, Decimal("50.0")),
        ("Роман", 2, "Роман Б", 3, Decimal("37.5")),
    ]
    assert rows[0].authors == "Тестовий Автор"


def test_top_books_respects_period(analytics_service, history):
    rows = analytics_service.top_books_by_genre(date(2025, 12, 1), date(2025, 12, 31), top_n=3)
    assert [(r.title, r.loans_count) for r in rows] == [("Роман В", 1)]


def test_monthly_trends_include_months_without_loans(analytics_service, history):
    rows = analytics_service.monthly_loan_trends(**PERIOD)

    assert [r.month for r in rows] == ["2026-01", "2026-02", "2026-03"]
    january, february, march = rows

    assert (january.loans_count, january.active_readers, january.late_returns) == (4, 2, 0)
    assert january.avg_days_held == Decimal("10.0")
    assert january.change_vs_prev is None
    assert january.moving_avg_3m == Decimal("4.0")

    assert (february.loans_count, february.active_readers) == (0, 0)
    assert february.avg_days_held is None
    assert february.change_vs_prev == -4
    assert february.change_pct == Decimal("-100.0")
    assert february.moving_avg_3m == Decimal("2.0")

    # Березень: 6 видач, плюс видача деактивованого читача - разом 7.
    assert (march.loans_count, march.active_readers, march.late_returns) == (7, 4, 1)
    assert march.avg_days_held == Decimal("10.1")  # (6 * 10 + 11) / 7
    assert march.change_vs_prev == 7
    assert march.change_pct is None  # ділення на нуль (у лютому 0) дає NULL
    assert march.moving_avg_3m == Decimal("3.7")  # (4 + 0 + 7) / 3


def test_member_segments(analytics_service, history):
    rows = analytics_service.member_segments(**PERIOD)
    members = history["members"]

    assert [r.member_id for r in rows] == [members["m1"], members["m2"], members["m3"]]
    first, second, third = rows

    assert (first.loans_count, first.late_count, first.activity_quartile) == (4, 0, 1)
    assert first.segment == "Найактивніший"
    assert first.fines_total == Decimal("0")

    assert (second.loans_count, second.late_rate_pct, second.segment) == (3, Decimal("0.0"), "Постійний")

    assert (third.loans_count, third.late_count, third.late_rate_pct) == (3, 1, Decimal("33.3"))
    assert third.segment == "Часто порушує терміни"
    assert third.fines_total == Decimal("20.00")
    assert third.avg_days_held == Decimal("10.3")  # (10 + 10 + 11) / 3


def test_member_segments_having_filter(analytics_service, history):
    rows = analytics_service.member_segments(**PERIOD, min_loans=4)
    assert [r.member_id for r in rows] == [history["members"]["m1"]]


def test_active_overdue_loan_counts_as_late(analytics_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory)
    loaned_at = datetime(2026, 4, 1, 10, 0, tzinfo=timezone.utc)
    create_loan(session_factory, member_id=member, copy_id=book.copy_ids[0],
                loaned_at=loaned_at, due_at=loaned_at + timedelta(days=21))

    row = analytics_service.member_segments(date(2026, 4, 1), date(2026, 4, 30))[0]

    # На "поточну" дату тестів (15.05.2026) книга вже прострочена, хоч і не повернена.
    assert (row.late_count, row.avg_days_held) == (1, None)


def test_invalid_period(analytics_service):
    with pytest.raises(ValidationError):
        analytics_service.monthly_loan_trends(date(2026, 3, 1), date(2026, 1, 1))
    with pytest.raises(ValidationError):
        analytics_service.top_books_by_genre(**PERIOD, top_n=0)
