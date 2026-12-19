"""ORM-моделі. Імпорт усіх класів тут потрібен, щоб SQLAlchemy зареєстрував
їх і зміг знайти зв'язки, описані рядками (наприклад, "BookCopy")."""

from library.models.base import Base
from library.models.catalog import Author, Book, BookAuthor, BookCopy, Genre, Publisher, book_genres
from library.models.circulation import Fine, Loan, Reservation
from library.models.members import Member, MembershipPlan

__all__ = [
    "Author",
    "Base",
    "Book",
    "BookAuthor",
    "BookCopy",
    "Fine",
    "Genre",
    "Loan",
    "Member",
    "MembershipPlan",
    "Publisher",
    "Reservation",
    "book_genres",
]
