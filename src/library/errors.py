"""Помилки предметної області.

Сервіси кидають лише ці винятки, тому верхні шари (API, тести) не залежать
від того, яку помилку повернув драйвер бази даних.
"""


class LibraryError(Exception):
    """Базовий клас для всіх очікуваних помилок застосунку."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationError(LibraryError):
    """Вхідні дані не пройшли перевірку ще до звернення до бази."""


class NotFoundError(LibraryError):
    """Запис, на який посилається запит, не існує."""


class ConflictError(LibraryError):
    """Порушено унікальність (наприклад, повторний ISBN або email)."""


class BusinessRuleError(LibraryError):
    """Операцію не можна виконати через правила бібліотеки."""


class BookUnavailableError(BusinessRuleError):
    """Немає вільного примірника книги."""


class LoanLimitExceededError(BusinessRuleError):
    """Читач перевищив ліміт книг свого тарифного плану."""


class UnpaidFinesError(BusinessRuleError):
    """У читача є несплачені штрафи."""


class InvalidStateError(BusinessRuleError):
    """Поточний стан запису не дозволяє цю операцію."""


class ConcurrentUpdateError(LibraryError):
    """Запис одночасно змінила інша операція (конфлікт версій або блокування)."""
