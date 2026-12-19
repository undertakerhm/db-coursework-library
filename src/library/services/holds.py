"""Що робити з примірником, який звільнився (повернення книги або скасування
бронювання): віддати першому в черзі або поставити на полицю."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from library.models import BookCopy, Reservation
from library.policies import RESERVATION_HOLD_DAYS
from library.repositories import reservation_repository
from library.statuses import CopyStatus, ReservationStatus


def release_copy(session: Session, copy: BookCopy, now: datetime) -> Reservation | None:
    reservation = reservation_repository.next_waiting_for_book(session, copy.book_id)
    if reservation is None:
        copy.status = CopyStatus.AVAILABLE
        return None

    reservation.status = ReservationStatus.READY
    reservation.copy_id = copy.id
    reservation.ready_until = now + timedelta(days=RESERVATION_HOLD_DAYS)
    copy.status = CopyStatus.RESERVED
    return reservation
