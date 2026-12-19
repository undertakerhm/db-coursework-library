"""Допустимі значення статусів. Вони збігаються з CHECK-обмеженнями в міграціях."""


class CopyStatus:
    AVAILABLE = "available"
    ON_LOAN = "on_loan"
    RESERVED = "reserved"
    LOST = "lost"
    WRITTEN_OFF = "written_off"


class CopyCondition:
    NEW = "new"
    GOOD = "good"
    WORN = "worn"
    DAMAGED = "damaged"

    ALL = (NEW, GOOD, WORN, DAMAGED)


class LoanStatus:
    ACTIVE = "active"
    RETURNED = "returned"


class ReservationStatus:
    WAITING = "waiting"
    READY = "ready"
    FULFILLED = "fulfilled"
    CANCELLED = "cancelled"

    OPEN = (WAITING, READY)


class FineReason:
    LATE_RETURN = "late_return"
    DAMAGE = "damage"
