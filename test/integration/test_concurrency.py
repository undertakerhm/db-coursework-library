"""Одночасні операції (race conditions).

Кожен тест запускає дві операції в окремих потоках, які стартують одночасно
(threading.Barrier). Порядок виконання заздалегідь невідомий, тому
перевіряється результат, який має бути однаковим за будь-якого порядку:
рівно одна операція успішна, друга отримує зрозумілу помилку.
"""

import threading
from collections.abc import Callable
from datetime import timedelta

from factories import NOW, count_rows, create_book, create_loan, create_member
from sqlalchemy import select

from library.errors import (
    BookUnavailableError,
    ConcurrentUpdateError,
    InvalidStateError,
    LoanLimitExceededError,
)
from library.models import BookCopy, Fine, Loan


def run_concurrently(*operations: Callable[[], object]) -> list[tuple[str, object]]:
    barrier = threading.Barrier(len(operations))
    results: list[tuple[str, object]] = [("not started", None)] * len(operations)

    def worker(index: int, operation: Callable[[], object]) -> None:
        barrier.wait()
        try:
            results[index] = ("ok", operation())
        except Exception as exc:  # noqa: BLE001 - тест збирає будь-яку помилку
            results[index] = ("error", exc)

    threads = [
        threading.Thread(target=worker, args=(index, operation))
        for index, operation in enumerate(operations)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return results


def split(results):
    successes = [value for status, value in results if status == "ok"]
    errors = [value for status, value in results if status == "error"]
    return successes, errors


def test_two_readers_compete_for_last_copy(circulation_service, session_factory):
    book = create_book(session_factory, copies=1)
    first = create_member(session_factory)
    second = create_member(session_factory)

    results = run_concurrently(
        lambda: circulation_service.checkout(first, [book.id]),
        lambda: circulation_service.checkout(second, [book.id]),
    )

    successes, errors = split(results)
    assert len(successes) == 1
    assert len(errors) == 1 and isinstance(errors[0], BookUnavailableError)
    assert count_rows(session_factory, Loan) == 1


def test_parallel_checkouts_cannot_bypass_loan_limit(circulation_service, session_factory):
    member = create_member(session_factory, plan="standard")  # ліміт 5
    for index in range(4):
        book = create_book(session_factory, title=f"На руках {index}")
        create_loan(session_factory, member_id=member, copy_id=book.copy_ids[0],
                    loaned_at=NOW - timedelta(days=1))
    book_a = create_book(session_factory, title="A")
    book_b = create_book(session_factory, title="B")

    results = run_concurrently(
        lambda: circulation_service.checkout(member, [book_a.id]),
        lambda: circulation_service.checkout(member, [book_b.id]),
    )

    successes, errors = split(results)
    assert len(successes) == 1
    assert len(errors) == 1 and isinstance(errors[0], LoanLimitExceededError)
    assert len(circulation_service.member_active_loans(member)) == 5


def test_same_loan_returned_twice_in_parallel(circulation_service, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory,
        member_id=member,
        copy_id=book.copy_ids[0],
        loaned_at=NOW - timedelta(days=30),
        due_at=NOW - timedelta(days=2),
    )

    results = run_concurrently(
        lambda: circulation_service.return_loan(loan_id),
        lambda: circulation_service.return_loan(loan_id),
    )

    successes, errors = split(results)
    assert len(successes) == 1
    assert len(errors) == 1 and isinstance(errors[0], InvalidStateError)
    # Пеню нараховано рівно один раз.
    assert count_rows(session_factory, Fine) == 1


def test_parallel_extensions_with_same_version(circulation_service, session_factory):
    member = create_member(session_factory, plan="premium")  # 3 продовження
    book = create_book(session_factory)
    loan_id = create_loan(
        session_factory,
        member_id=member,
        copy_id=book.copy_ids[0],
        loaned_at=NOW - timedelta(days=5),
        due_at=NOW + timedelta(days=25),
    )

    results = run_concurrently(
        lambda: circulation_service.extend_loan(loan_id, expected_version=1),
        lambda: circulation_service.extend_loan(loan_id, expected_version=1),
    )

    successes, errors = split(results)
    assert len(successes) == 1
    assert len(errors) == 1 and isinstance(errors[0], ConcurrentUpdateError)
    with session_factory() as session:
        loan = session.get(Loan, loan_id)
        assert loan.renewals_count == 1
        assert loan.version == 2


def test_locked_copy_is_skipped(circulation_service, session_factory):
    """Поки інша транзакція тримає блокування на першому примірнику,
    видача не чекає, а одразу бере наступний вільний (SKIP LOCKED)."""
    book = create_book(session_factory, copies=2)
    member = create_member(session_factory)

    with session_factory.begin() as other_transaction:
        other_transaction.execute(
            select(BookCopy).where(BookCopy.id == book.copy_ids[0]).with_for_update()
        ).all()

        loan = circulation_service.checkout(member, [book.id]).loans[0]

        assert loan.copy_id == book.copy_ids[1]
