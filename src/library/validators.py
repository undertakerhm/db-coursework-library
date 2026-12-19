"""Перевірка вхідних даних перед записом у базу.

Частину правил дублюють CHECK-обмеження в базі. Перевірка в коді потрібна,
щоб повернути користувачу зрозуміле повідомлення, а обмеження в базі - щоб
некоректні дані не потрапили туди іншим шляхом.
"""

from __future__ import annotations

import re
from decimal import Decimal

from library.errors import ValidationError
from library.statuses import CopyCondition

MAX_COPIES_PER_ACQUISITION = 50
MAX_PAGE_SIZE = 100

_ISBN_SEPARATORS = re.compile(r"[\s-]")
_ISBN10 = re.compile(r"[0-9]{9}[0-9X]")
_ISBN13 = re.compile(r"97[89][0-9]{10}")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE_SEPARATORS = re.compile(r"[\s()-]")
_PHONE = re.compile(r"\+?[0-9]{10,15}")
_LANGUAGE = re.compile(r"[a-z]{2}")


def isbn13_check_digit(first12: str) -> int:
    """Контрольна цифра ISBN-13: зважена сума цифр з вагами 1 і 3 по черзі."""
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(first12))
    return (10 - total % 10) % 10


def _isbn10_is_valid(isbn10: str) -> bool:
    total = 0
    for position, char in enumerate(isbn10):
        value = 10 if char == "X" else int(char)
        total += (10 - position) * value
    return total % 11 == 0


def normalize_isbn(raw: str) -> str:
    """Приводить ISBN до 13 цифр без дефісів. ISBN-10 конвертується в ISBN-13."""
    value = _ISBN_SEPARATORS.sub("", raw or "").upper()

    if len(value) == 10:
        if not _ISBN10.fullmatch(value) or not _isbn10_is_valid(value):
            raise ValidationError(f"Некоректний ISBN-10: {raw}")
        core = "978" + value[:9]
        return core + str(isbn13_check_digit(core))

    if len(value) == 13:
        if not _ISBN13.fullmatch(value):
            raise ValidationError(f"ISBN-13 має складатися з цифр і починатися з 978 або 979: {raw}")
        if int(value[12]) != isbn13_check_digit(value[:12]):
            raise ValidationError(f"Невірна контрольна цифра ISBN: {raw}")
        return value

    raise ValidationError("ISBN має містити 10 або 13 цифр")


def require_text(value: str | None, label: str, max_length: int) -> str:
    text = (value or "").strip()
    if not text:
        raise ValidationError(f"Поле '{label}' не може бути порожнім")
    if len(text) > max_length:
        raise ValidationError(f"Поле '{label}' задовге (максимум {max_length} символів)")
    return text


def optional_text(value: str | None, label: str, max_length: int) -> str | None:
    if value is None or not value.strip():
        return None
    return require_text(value, label, max_length)


def validate_publication_year(year: int, current_year: int) -> None:
    if not 1450 <= year <= current_year + 1:
        raise ValidationError(f"Рік видання має бути в межах 1450-{current_year + 1}")


def validate_birth_year(year: int | None, current_year: int) -> None:
    if year is not None and not 1000 <= year <= current_year:
        raise ValidationError(f"Рік народження автора має бути в межах 1000-{current_year}")


def validate_page_count(pages: int) -> None:
    if not 1 <= pages <= 10000:
        raise ValidationError("Кількість сторінок має бути від 1 до 10000")


def validate_language(code: str) -> str:
    normalized = (code or "").strip().lower()
    if not _LANGUAGE.fullmatch(normalized):
        raise ValidationError("Мову вказують двобуквеним кодом ISO 639-1, наприклад uk або en")
    return normalized


def validate_copies_count(count: int) -> None:
    if not 1 <= count <= MAX_COPIES_PER_ACQUISITION:
        raise ValidationError(
            f"Кількість примірників має бути від 1 до {MAX_COPIES_PER_ACQUISITION}"
        )


def validate_price(price: Decimal | None) -> None:
    if price is not None and not Decimal("0") <= price <= Decimal("999999.99"):
        raise ValidationError("Ціна примірника має бути в межах від 0 до 999999.99")


def validate_unique_ids(ids: list[int], label: str) -> None:
    if any(item <= 0 for item in ids):
        raise ValidationError(f"Ідентифікатори {label} мають бути додатними")
    if len(set(ids)) != len(ids):
        raise ValidationError(f"Список {label} містить повтори")


def normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if len(value) > 255 or not _EMAIL.fullmatch(value):
        raise ValidationError(f"Некоректна адреса електронної пошти: {email}")
    return value


def normalize_phone(phone: str | None) -> str | None:
    if phone is None or not phone.strip():
        return None
    value = _PHONE_SEPARATORS.sub("", phone)
    if not _PHONE.fullmatch(value):
        raise ValidationError(f"Некоректний номер телефону: {phone}")
    return value


def validate_condition(condition: str) -> None:
    if condition not in CopyCondition.ALL:
        allowed = ", ".join(CopyCondition.ALL)
        raise ValidationError(f"Невідомий стан примірника '{condition}'. Допустимі: {allowed}")


def validate_pagination(limit: int, offset: int) -> None:
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValidationError(f"Параметр limit має бути від 1 до {MAX_PAGE_SIZE}")
    if offset < 0:
        raise ValidationError("Параметр offset не може бути від'ємним")
