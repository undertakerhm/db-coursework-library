"""Звіти для керівництва бібліотеки на основі аналітичних запитів."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from library.clock import Clock, utc_now
from library.db import SessionFactory, transaction
from library.errors import ValidationError
from library.repositories import analytics_repository
from library.schemas import MemberSegmentRow, MonthlyTrendRow, TopBookRow

MAX_REPORT_DAYS = 366 * 5


def _period(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """Обидві дати включно -> напіввідкритий інтервал [початок, кінець) в UTC."""
    if date_from > date_to:
        raise ValidationError("Дата початку періоду пізніша за дату кінця")
    if (date_to - date_from).days > MAX_REPORT_DAYS:
        raise ValidationError("Період звіту не може перевищувати п'ять років")
    start = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return start, end


class AnalyticsService:
    def __init__(self, session_factory: SessionFactory, clock: Clock = utc_now) -> None:
        self._session_factory = session_factory
        self._clock = clock

    def top_books_by_genre(self, date_from: date, date_to: date, top_n: int = 3) -> list[TopBookRow]:
        if not 1 <= top_n <= 20:
            raise ValidationError("Кількість книг у топі має бути від 1 до 20")
        start, end = _period(date_from, date_to)
        with transaction(self._session_factory) as session:
            rows = analytics_repository.top_books_by_genre(
                session, date_from=start, date_to=end, top_n=top_n
            )
        return [TopBookRow.model_validate(dict(row)) for row in rows]

    def monthly_loan_trends(self, date_from: date, date_to: date) -> list[MonthlyTrendRow]:
        start, end = _period(date_from, date_to)
        with transaction(self._session_factory) as session:
            rows = analytics_repository.monthly_loan_trends(session, date_from=start, date_to=end)
        return [MonthlyTrendRow.model_validate(dict(row)) for row in rows]

    def member_segments(
        self, date_from: date, date_to: date, min_loans: int = 1
    ) -> list[MemberSegmentRow]:
        if min_loans < 1:
            raise ValidationError("Мінімальна кількість видач має бути не менше 1")
        start, end = _period(date_from, date_to)
        with transaction(self._session_factory) as session:
            rows = analytics_repository.member_segments(
                session, date_from=start, date_to=end, as_of=self._clock(), min_loans=min_loans
            )
        return [MemberSegmentRow.model_validate(dict(row)) for row in rows]
