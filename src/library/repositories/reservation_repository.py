from __future__ import annotations

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from library.models import Reservation
from library.statuses import ReservationStatus


def get_open_for_member(
    session: Session, *, book_id: int, member_id: int, for_update: bool = True
) -> Reservation | None:
    stmt = select(Reservation).where(
        Reservation.book_id == book_id,
        Reservation.member_id == member_id,
        Reservation.status.in_(ReservationStatus.OPEN),
    )
    if for_update:
        stmt = stmt.with_for_update()
    return session.scalars(stmt).first()


def list_open_for_member(session: Session, member_id: int) -> list[Reservation]:
    stmt = (
        select(Reservation)
        .where(
            Reservation.member_id == member_id,
            Reservation.status.in_(ReservationStatus.OPEN),
        )
        .order_by(Reservation.id)
        .with_for_update()
    )
    return list(session.scalars(stmt))


def next_waiting_for_book(session: Session, book_id: int) -> Reservation | None:
    """Перше бронювання в черзі (хто раніше забронював, той раніше отримає)."""
    stmt = (
        select(Reservation)
        .where(Reservation.book_id == book_id, Reservation.status == ReservationStatus.WAITING)
        .order_by(Reservation.created_at, Reservation.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    return session.scalars(stmt).first()


def has_waiting(session: Session, book_id: int) -> bool:
    stmt = select(
        exists().where(
            Reservation.book_id == book_id, Reservation.status == ReservationStatus.WAITING
        )
    )
    return bool(session.scalar(stmt))
