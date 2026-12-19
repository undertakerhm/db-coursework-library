"""Обіг книг: видача, повернення, продовження та бронювання."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from library import policies, validators
from library.clock import Clock, utc_now
from library.db import SessionFactory, transaction
from library.errors import (
    BookUnavailableError,
    ConcurrentUpdateError,
    ConflictError,
    InvalidStateError,
    LoanLimitExceededError,
    NotFoundError,
    UnpaidFinesError,
    ValidationError,
)
from library.models import BookCopy, Fine, Loan, Reservation
from library.repositories import book_repository, loan_repository, member_repository
from library.repositories import reservation_repository
from library.schemas import (
    ActiveLoanItem,
    CheckoutResult,
    LoanRead,
    OverdueLoanItem,
    Page,
    ReservationRead,
    ReturnResult,
)
from library.services import holds, mappers
from library.statuses import (
    CopyCondition,
    CopyStatus,
    FineReason,
    LoanStatus,
    ReservationStatus,
)


class CirculationService:
    def __init__(self, session_factory: SessionFactory, clock: Clock = utc_now) -> None:
        self._session_factory = session_factory
        self._clock = clock

    # ------------------------------------------------------------------
    # Сценарій створення: видача кількох книг за один раз
    # ------------------------------------------------------------------

    def checkout(self, member_id: int, book_ids: list[int]) -> CheckoutResult:
        """Видає читачу по одному примірнику кожної книги зі списку.

        Або видаються всі книги, або жодна: якщо хоча б однієї немає в наявності,
        транзакція відкочується і вже "зайняті" примірники повертаються на полицю.
        """
        if not book_ids:
            raise ValidationError("Список книг для видачі порожній")
        if len(book_ids) > policies.MAX_BOOKS_PER_CHECKOUT:
            raise ValidationError(
                f"За один раз можна взяти не більше {policies.MAX_BOOKS_PER_CHECKOUT} книг"
            )
        validators.validate_unique_ids(book_ids, "книг")
        now = self._clock()

        with transaction(self._session_factory) as session:
            # Песимістичне блокування читача. Дві паралельні видачі одному
            # читачу виконаються по черзі, тому ліміт книг не вдасться обійти.
            member = member_repository.get_member(session, member_id, for_update=True)
            if member is None:
                raise NotFoundError(f"Читача з id={member_id} не знайдено")
            if not member.is_active:
                raise InvalidStateError("Абонемент читача закрито")

            plan = member.plan
            on_hands = loan_repository.count_active_loans(session, member.id)
            if on_hands + len(book_ids) > plan.max_active_loans:
                raise LoanLimitExceededError(
                    f"За планом «{plan.name}» можна мати не більше {plan.max_active_loans} книг. "
                    f"Зараз на руках: {on_hands}, запитано ще: {len(book_ids)}"
                )
            debt = loan_repository.unpaid_fines_total(session, member.id)
            if debt > 0:
                raise UnpaidFinesError(f"У читача є несплачені штрафи на суму {debt} грн")
            if loan_repository.has_overdue_loans(session, member.id, now):
                raise InvalidStateError("Спочатку потрібно повернути прострочені книги")

            due_at = policies.due_date(now, plan.loan_period_days)
            loans: list[Loan] = []
            for book_id in book_ids:
                book = book_repository.get_book(session, book_id)
                if book is None:
                    raise NotFoundError(f"Книгу з id={book_id} не знайдено")
                if loan_repository.member_has_book(session, member.id, book_id):
                    raise InvalidStateError(f"Читач уже має примірник книги «{book.title}»")

                copy = self._take_copy(session, member.id, book_id, now)
                if copy is None:
                    raise BookUnavailableError(f"Немає вільних примірників книги «{book.title}»")

                copy.status = CopyStatus.ON_LOAN
                loan = Loan(
                    copy=copy,
                    member=member,
                    loaned_at=now,
                    due_at=due_at,
                    status=LoanStatus.ACTIVE,
                    renewals_count=0,
                )
                session.add(loan)
                loans.append(loan)

            session.flush()
            return CheckoutResult(
                member_id=member.id, loans=[mappers.loan_read(loan) for loan in loans]
            )

    @staticmethod
    def _take_copy(
        session: Session, member_id: int, book_id: int, now: datetime
    ) -> BookCopy | None:
        """Примірник для видачі: відкладений для цього читача або перший вільний."""
        reservation = reservation_repository.get_open_for_member(
            session, book_id=book_id, member_id=member_id
        )
        if reservation is not None and reservation.status == ReservationStatus.READY:
            assert reservation.copy_id is not None  # гарантує ck_reservations_ready_has_copy
            copy = loan_repository.get_copy_for_update(session, reservation.copy_id)
            reservation.status = ReservationStatus.FULFILLED
            reservation.closed_at = now
            return copy

        copy = loan_repository.lock_available_copy(session, book_id)
        if copy is not None and reservation is not None:
            # Читач стояв у черзі, але примірник з'явився на полиці (наприклад,
            # надійшли нові) - бронювання вважається виконаним.
            reservation.status = ReservationStatus.FULFILLED
            reservation.closed_at = now
        return copy

    # ------------------------------------------------------------------
    # Сценарій оновлення з песимістичним блокуванням: повернення книги
    # ------------------------------------------------------------------

    def return_loan(self, loan_id: int, condition: str | None = None) -> ReturnResult:
        """Приймає книгу назад.

        Закриває видачу, нараховує пеню за прострочення та штраф за
        пошкодження, а примірник віддає першому читачу в черзі бронювань
        або ставить на полицю.
        """
        if condition is not None:
            validators.validate_condition(condition)
        now = self._clock()

        with transaction(self._session_factory) as session:
            # SELECT ... FOR UPDATE: якщо ту саму видачу паралельно закриває
            # інший бібліотекар, він дочекається завершення цієї транзакції,
            # побачить статус 'returned' і отримає помилку замість подвійного штрафу.
            loan = loan_repository.get_loan_for_update(session, loan_id)
            if loan is None:
                raise NotFoundError(f"Видачу з id={loan_id} не знайдено")
            if loan.status != LoanStatus.ACTIVE:
                raise InvalidStateError("Цю видачу вже закрито, книгу повернуто раніше")

            copy = loan_repository.get_copy_for_update(session, loan.copy_id)
            assert copy is not None  # гарантує зовнішній ключ fk_loans_copy
            plan = loan.member.plan

            loan.status = LoanStatus.RETURNED
            loan.returned_at = now

            fines: list[Fine] = []
            fee = policies.late_fee(loan.due_at, now, plan.daily_fine)
            if fee > 0:
                fines.append(
                    Fine(loan_id=loan.id, reason=FineReason.LATE_RETURN, amount=fee, issued_at=now)
                )
            if condition is not None:
                if condition == CopyCondition.DAMAGED and copy.condition != CopyCondition.DAMAGED:
                    fines.append(
                        Fine(
                            loan_id=loan.id,
                            reason=FineReason.DAMAGE,
                            amount=policies.damage_fee(copy.price),
                            issued_at=now,
                        )
                    )
                copy.condition = condition
            session.add_all(fines)

            reservation = holds.release_copy(session, copy, now)

            session.flush()
            return ReturnResult(
                loan=mappers.loan_read(loan),
                fines=[mappers.fine_read(fine) for fine in fines],
                copy_status=copy.status,
                reserved_for_member_id=reservation.member_id if reservation else None,
            )

    # ------------------------------------------------------------------
    # Сценарій оновлення з оптимістичним блокуванням: продовження терміну
    # ------------------------------------------------------------------

    def extend_loan(self, loan_id: int, expected_version: int) -> LoanRead:
        """Продовжує термін видачі на ще один строк тарифного плану.

        Клієнт передає версію видачі, яку бачив. Рядок не блокується на час
        перевірок: конфлікт виявляється в момент UPDATE (WHERE version = ...).
        Продовження - рідка операція, тому оптимістичний підхід тут доречніший,
        ніж утримувати блокування.
        """
        now = self._clock()

        with transaction(self._session_factory) as session:
            loan = loan_repository.get_loan(session, loan_id)
            if loan is None:
                raise NotFoundError(f"Видачу з id={loan_id} не знайдено")
            if loan.version != expected_version:
                raise ConcurrentUpdateError(
                    f"Дані видачі застаріли (ваша версія {expected_version}, "
                    f"актуальна {loan.version}). Оновіть дані та повторіть спробу"
                )
            if loan.status != LoanStatus.ACTIVE:
                raise InvalidStateError("Повернену книгу продовжити не можна")
            if loan.due_at < now:
                raise InvalidStateError("Прострочену видачу продовжити не можна, спочатку поверніть книгу")

            plan = loan.member.plan
            if loan.renewals_count >= plan.max_renewals:
                raise InvalidStateError(
                    f"Вичерпано кількість продовжень за планом «{plan.name}»: {plan.max_renewals}"
                )
            if reservation_repository.has_waiting(session, loan.copy.book_id):
                raise InvalidStateError("Цю книгу чекають інші читачі, продовження неможливе")

            loan.due_at = policies.renewed_due_date(loan.due_at, plan.loan_period_days)
            loan.renewals_count += 1

            # UPDATE loans SET ..., version = version + 1 WHERE id = ? AND version = ?
            # Якщо рядок встигли змінити, StaleDataError -> ConcurrentUpdateError.
            session.flush()
            return mappers.loan_read(loan)

    # ------------------------------------------------------------------
    # Бронювання
    # ------------------------------------------------------------------

    def reserve_book(self, member_id: int, book_id: int) -> ReservationRead:
        """Ставить читача в чергу на книгу, усі примірники якої зараз видані."""
        now = self._clock()

        with transaction(self._session_factory) as session:
            member = member_repository.get_member(session, member_id)
            if member is None:
                raise NotFoundError(f"Читача з id={member_id} не знайдено")
            if not member.is_active:
                raise InvalidStateError("Абонемент читача закрито")
            book = book_repository.get_book(session, book_id)
            if book is None:
                raise NotFoundError(f"Книгу з id={book_id} не знайдено")
            if loan_repository.count_available_copies(session, book_id) > 0:
                raise InvalidStateError("Книга є в наявності, її можна взяти без бронювання")
            if loan_repository.member_has_book(session, member_id, book_id):
                raise InvalidStateError("Ця книга вже є в читача")
            existing = reservation_repository.get_open_for_member(
                session, book_id=book_id, member_id=member_id, for_update=False
            )
            if existing is not None:
                raise ConflictError("Читач уже стоїть у черзі на цю книгу")

            reservation = Reservation(
                book_id=book_id,
                member_id=member_id,
                status=ReservationStatus.WAITING,
                created_at=now,
            )
            session.add(reservation)
            session.flush()
            return mappers.reservation_read(reservation)

    # ------------------------------------------------------------------
    # Прості запити
    # ------------------------------------------------------------------

    def member_active_loans(self, member_id: int) -> list[ActiveLoanItem]:
        now = self._clock()
        with transaction(self._session_factory) as session:
            if member_repository.get_member(session, member_id) is None:
                raise NotFoundError(f"Читача з id={member_id} не знайдено")
            rows = loan_repository.list_active_loans_for_member(session, member_id)
        return [
            ActiveLoanItem(
                loan_id=row.loan_id,
                book_title=row.book_title,
                inventory_number=row.inventory_number,
                loaned_at=row.loaned_at,
                due_at=row.due_at,
                renewals_count=row.renewals_count,
                version=row.version,
                is_overdue=row.due_at < now,
            )
            for row in rows
        ]

    def overdue_loans(self, limit: int = 20, offset: int = 0) -> Page[OverdueLoanItem]:
        validators.validate_pagination(limit, offset)
        now = self._clock()
        with transaction(self._session_factory) as session:
            rows, total = loan_repository.list_overdue_loans(
                session, now=now, limit=limit, offset=offset
            )
        items = [
            OverdueLoanItem(
                loan_id=row.loan_id,
                member_id=row.member_id,
                card_number=row.card_number,
                member_name=f"{row.first_name} {row.last_name}",
                email=row.email,
                book_title=row.book_title,
                inventory_number=row.inventory_number,
                due_at=row.due_at,
                days_overdue=policies.overdue_days(row.due_at, now),
            )
            for row in rows
        ]
        return Page[OverdueLoanItem](items=items, total=total, limit=limit, offset=offset)
