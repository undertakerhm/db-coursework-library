"""Читачі: реєстрація, перегляд, закриття абонемента (м'яке видалення), оплата штрафів."""

from __future__ import annotations

from datetime import date

from sqlalchemy import update

from library import validators
from library.clock import Clock, utc_now
from library.db import SessionFactory, transaction
from library.errors import ConflictError, InvalidStateError, NotFoundError, UnpaidFinesError, ValidationError
from library.models import Fine, Member
from library.repositories import loan_repository, member_repository, reservation_repository
from library.schemas import (
    FineRead,
    MemberCreate,
    MemberDeactivationResult,
    MemberListItem,
    MemberRead,
    Page,
)
from library.services import holds, mappers
from library.statuses import ReservationStatus


class MemberService:
    def __init__(self, session_factory: SessionFactory, clock: Clock = utc_now) -> None:
        self._session_factory = session_factory
        self._clock = clock

    def register_member(self, data: MemberCreate) -> MemberRead:
        now = self._clock()
        first_name = validators.require_text(data.first_name, "Ім'я", 100)
        last_name = validators.require_text(data.last_name, "Прізвище", 100)
        email = validators.normalize_email(data.email)
        phone = validators.normalize_phone(data.phone)
        if data.birth_date is not None and not date(1900, 1, 1) <= data.birth_date <= now.date():
            raise ValidationError("Некоректна дата народження")

        with transaction(self._session_factory) as session:
            plan = member_repository.get_plan_by_code(session, data.plan_code)
            if plan is None:
                raise NotFoundError(f"Тарифного плану '{data.plan_code}' не існує")
            if member_repository.active_email_exists(session, email):
                raise ConflictError(f"Активний читач з email {email} уже зареєстрований")

            member = Member(
                first_name=first_name,
                last_name=last_name,
                email=email,
                phone=phone,
                birth_date=data.birth_date,
                plan=plan,
                registered_at=now,
            )
            session.add(member)
            session.flush()
            return mappers.member_read(member)

    def get_member(self, member_id: int) -> MemberRead:
        """Повертає читача навіть після деактивації: картка потрібна для історії."""
        with transaction(self._session_factory) as session:
            member = member_repository.get_member(session, member_id)
            if member is None:
                raise NotFoundError(f"Читача з id={member_id} не знайдено")
            return mappers.member_read(member)

    def list_members(
        self, plan_code: str | None = None, limit: int = 20, offset: int = 0
    ) -> Page[MemberListItem]:
        """Активні читачі. Деактивовані (deleted_at IS NOT NULL) у список не потрапляють."""
        validators.validate_pagination(limit, offset)
        with transaction(self._session_factory) as session:
            rows, total = member_repository.list_active_members(
                session, plan_code=plan_code, limit=limit, offset=offset
            )
        items = [
            MemberListItem(
                id=row.id,
                card_number=row.card_number,
                full_name=f"{row.last_name} {row.first_name}",
                email=row.email,
                plan_code=row.plan_code,
                registered_at=row.registered_at,
            )
            for row in rows
        ]
        return Page[MemberListItem](items=items, total=total, limit=limit, offset=offset)

    # ------------------------------------------------------------------
    # Сценарій м'якого видалення
    # ------------------------------------------------------------------

    def deactivate_member(self, member_id: int) -> MemberDeactivationResult:
        """Закриває абонемент читача.

        Запис не видаляється фізично: на нього посилаються видачі та штрафи,
        а вони потрібні для звітів. Натомість заповнюється deleted_at, і читач
        зникає зі звичайних списків. Відкриті бронювання скасовуються, а
        відкладені для нього примірники передаються наступним у черзі.
        """
        now = self._clock()

        with transaction(self._session_factory) as session:
            member = member_repository.get_member(session, member_id, for_update=True)
            if member is None:
                raise NotFoundError(f"Читача з id={member_id} не знайдено")
            if not member.is_active:
                raise InvalidStateError("Абонемент цього читача вже закрито")

            on_hands = loan_repository.count_active_loans(session, member.id)
            if on_hands > 0:
                raise InvalidStateError(
                    f"На руках у читача книг: {on_hands}. Спочатку їх потрібно повернути"
                )
            debt = loan_repository.unpaid_fines_total(session, member.id)
            if debt > 0:
                raise UnpaidFinesError(
                    f"Перед закриттям абонемента потрібно сплатити штрафи на суму {debt} грн"
                )

            reservations = reservation_repository.list_open_for_member(session, member.id)
            for reservation in reservations:
                held_copy_id = (
                    reservation.copy_id if reservation.status == ReservationStatus.READY else None
                )
                reservation.status = ReservationStatus.CANCELLED
                reservation.closed_at = now
                if held_copy_id is not None:
                    copy = loan_repository.get_copy_for_update(session, held_copy_id)
                    assert copy is not None
                    holds.release_copy(session, copy, now)

            member.deleted_at = now
            session.flush()
            return MemberDeactivationResult(
                member=mappers.member_read(member),
                cancelled_reservations=len(reservations),
            )

    # ------------------------------------------------------------------
    # Оплата штрафу: умовне оновлення
    # ------------------------------------------------------------------

    def pay_fine(self, fine_id: int) -> FineRead:
        """Позначає штраф сплаченим.

        Умова paid_at IS NULL у самому UPDATE робить операцію атомарною:
        навіть якщо оплату провести двічі одночасно, оновиться лише один раз.
        """
        now = self._clock()
        fines = Fine.__table__

        with transaction(self._session_factory) as session:
            updated = session.execute(
                update(fines)
                .where(fines.c.id == fine_id, fines.c.paid_at.is_(None))
                .values(paid_at=now)
                .returning(fines.c.id)
            ).first()
            fine = session.get(Fine, fine_id)
            if fine is None:
                raise NotFoundError(f"Штраф з id={fine_id} не знайдено")
            if updated is None:
                raise InvalidStateError("Цей штраф уже сплачено")
            return mappers.fine_read(fine)
