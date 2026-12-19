"""Джерело поточного часу.

Сервіси отримують функцію-годинник через конструктор. У робочому режимі це
справжній час, а в тестах - фіксована дата, тому перевірки прострочень і
штрафів дають однаковий результат у будь-який день.
"""

from collections.abc import Callable
from datetime import datetime, timezone

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
