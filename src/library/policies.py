"""Правила бібліотеки, які не залежать від бази даних: терміни та штрафи.

Винесені окремо, щоб їх можна було перевірити звичайними модульними тестами.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

# Пеня нараховується максимум за 60 днів, далі сума не росте.
MAX_FINE_DAYS = 60

# За пошкодження - 30% вартості примірника, але не менше 50 грн.
# Якщо вартість невідома, береться фіксована сума.
DAMAGE_FEE_RATE = Decimal("0.30")
MIN_DAMAGE_FEE = Decimal("50.00")
DEFAULT_DAMAGE_FEE = Decimal("150.00")

# Скільки днів повернений примірник чекає на читача з черги бронювань.
RESERVATION_HOLD_DAYS = 3

# Скільки різних книг можна взяти за одну видачу.
MAX_BOOKS_PER_CHECKOUT = 10

_CENT = Decimal("0.01")


def due_date(loaned_at: datetime, period_days: int) -> datetime:
    return loaned_at + timedelta(days=period_days)


def overdue_days(due_at: datetime, returned_at: datetime) -> int:
    """Кількість розпочатих днів прострочення (1 година запізнення = 1 день)."""
    if returned_at <= due_at:
        return 0
    return math.ceil((returned_at - due_at).total_seconds() / 86400)


def late_fee(due_at: datetime, returned_at: datetime, daily_fine: Decimal) -> Decimal:
    days = min(overdue_days(due_at, returned_at), MAX_FINE_DAYS)
    return (Decimal(days) * daily_fine).quantize(_CENT)


def damage_fee(copy_price: Decimal | None) -> Decimal:
    if copy_price is None:
        return DEFAULT_DAMAGE_FEE
    fee = (copy_price * DAMAGE_FEE_RATE).quantize(_CENT, rounding=ROUND_HALF_UP)
    return max(fee, MIN_DAMAGE_FEE)


def renewed_due_date(current_due_at: datetime, period_days: int) -> datetime:
    """Продовження рахується від поточного терміну, а не від дня звернення."""
    return current_due_at + timedelta(days=period_days)
