"""Сценарії роботи з каталогом: додавання, пошук і видалення книг."""

from __future__ import annotations

from library import validators
from library.clock import Clock, utc_now
from library.db import SessionFactory, transaction
from library.errors import ConflictError, InvalidStateError, NotFoundError, ValidationError
from library.models import Author, Book, BookAuthor, BookCopy, Publisher
from library.repositories import book_repository
from library.schemas import (
    BookCreate,
    BookDeletionResult,
    BookDetails,
    BookListItem,
    NewAuthor,
    Page,
)
from library.services import mappers
from library.statuses import CopyCondition, CopyStatus


class CatalogService:
    def __init__(self, session_factory: SessionFactory, clock: Clock = utc_now) -> None:
        self._session_factory = session_factory
        self._clock = clock

    # ------------------------------------------------------------------
    # Сценарій створення: надходження нової книги
    # ------------------------------------------------------------------

    def add_book(self, data: BookCreate) -> BookDetails:
        """Реєструє нову книгу разом з авторами, жанрами та примірниками.

        В одній транзакції: за потреби створюється видавництво і нові автори,
        потім книга, зв'язки з авторами й жанрами та N примірників з
        інвентарними номерами. Якщо будь-який крок не вдався, не зберігається
        нічого.
        """
        now = self._clock()

        # 1. Перевірка даних ще до відкриття транзакції.
        isbn = validators.normalize_isbn(data.isbn)
        title = validators.require_text(data.title, "Назва", 300)
        validators.validate_publication_year(data.publication_year, now.year)
        validators.validate_page_count(data.page_count)
        language = validators.validate_language(data.language)
        description = validators.optional_text(data.description, "Опис", 5000)
        publisher_name = validators.require_text(data.publisher_name, "Видавництво", 200)
        publisher_city = validators.optional_text(data.publisher_city, "Місто", 100)
        validators.validate_copies_count(data.copies_count)
        validators.validate_price(data.copy_price)
        validators.validate_unique_ids(data.author_ids, "авторів")
        validators.validate_unique_ids(data.genre_ids, "жанрів")
        if not data.author_ids and not data.new_authors:
            raise ValidationError("У книги має бути хоча б один автор")
        if not data.genre_ids:
            raise ValidationError("Вкажіть хоча б один жанр")
        new_authors = [self._validated_author(author, now.year) for author in data.new_authors]

        # 2. Запис у базу.
        with transaction(self._session_factory) as session:
            # Попередня перевірка дає зрозуміле повідомлення. Якщо дві транзакції
            # пройдуть її одночасно, другу все одно зупинить uq_books_isbn.
            if book_repository.isbn_exists(session, isbn):
                raise ConflictError(f"Книга з ISBN {isbn} уже є в каталозі")

            existing_authors = {
                author.id: author
                for author in book_repository.get_authors_by_ids(session, data.author_ids)
            }
            missing_authors = [i for i in data.author_ids if i not in existing_authors]
            if missing_authors:
                raise NotFoundError(f"Не знайдено авторів з id: {_join_ids(missing_authors)}")

            genres = book_repository.get_genres_by_ids(session, data.genre_ids)
            missing_genres = sorted(set(data.genre_ids) - {genre.id for genre in genres})
            if missing_genres:
                raise NotFoundError(f"Не знайдено жанрів з id: {_join_ids(missing_genres)}")

            publisher = book_repository.find_publisher_by_name(session, publisher_name)
            if publisher is None:
                publisher = Publisher(name=publisher_name, city=publisher_city)
                session.add(publisher)

            book = Book(
                isbn=isbn,
                title=title,
                publisher=publisher,
                publication_year=data.publication_year,
                page_count=data.page_count,
                language=language,
                description=description,
            )
            ordered_authors = [existing_authors[i] for i in data.author_ids] + new_authors
            book.author_links = [
                BookAuthor(author=author, author_order=position)
                for position, author in enumerate(ordered_authors, start=1)
            ]
            book.genres = genres
            book.copies = [
                BookCopy(
                    status=CopyStatus.AVAILABLE,
                    condition=CopyCondition.NEW,
                    price=data.copy_price,
                    acquired_on=now.date(),
                )
                for _ in range(data.copies_count)
            ]
            session.add(book)

            # flush відправляє всі INSERT у базу всередині транзакції. Порушення
            # обмежень з'являються тут, а COMMIT виконується лише після виходу з блоку.
            session.flush()
            return mappers.book_details(book)

    @staticmethod
    def _validated_author(author: NewAuthor, current_year: int) -> Author:
        validators.validate_birth_year(author.birth_year, current_year)
        return Author(
            first_name=validators.require_text(author.first_name, "Ім'я автора", 100),
            last_name=validators.require_text(author.last_name, "Прізвище автора", 100),
            birth_year=author.birth_year,
            country=validators.optional_text(author.country, "Країна", 100),
        )

    # ------------------------------------------------------------------
    # Читання
    # ------------------------------------------------------------------

    def get_book(self, book_id: int) -> BookDetails:
        with transaction(self._session_factory) as session:
            book = book_repository.get_book_with_details(session, book_id)
            if book is None:
                raise NotFoundError(f"Книгу з id={book_id} не знайдено")
            return mappers.book_details(book)

    def search_books(
        self,
        query: str | None = None,
        genre_id: int | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Page[BookListItem]:
        validators.validate_pagination(limit, offset)
        with transaction(self._session_factory) as session:
            rows, total = book_repository.search_books(
                session, query=query, genre_id=genre_id, limit=limit, offset=offset
            )
            authors = book_repository.get_author_names(session, [row.id for row in rows])
            items = [
                BookListItem(
                    id=row.id,
                    isbn=row.isbn,
                    title=row.title,
                    publication_year=row.publication_year,
                    publisher=row.publisher,
                    authors=authors.get(row.id, ""),
                    available_copies=row.available_copies,
                    total_copies=row.total_copies,
                )
                for row in rows
            ]
        return Page[BookListItem](items=items, total=total, limit=limit, offset=offset)

    # ------------------------------------------------------------------
    # Сценарій жорсткого видалення
    # ------------------------------------------------------------------

    def delete_book(self, book_id: int, *, remove_orphan_authors: bool = True) -> BookDeletionResult:
        """Фізично видаляє книгу, яку додали помилково і ще жодного разу не видавали.

        Примірники, зв'язки з авторами та жанрами і бронювання видаляються
        каскадно (ON DELETE CASCADE). Автори, у яких після цього не лишилося
        жодної книги, теж видаляються, щоб не засмічувати довідник.
        Книгу з історією видач видалити не можна: це знищило б історію.
        """
        with transaction(self._session_factory) as session:
            # FOR UPDATE блокує рядок книги до кінця транзакції. Якщо паралельно
            # хтось встигне видати примірник, DELETE зупинить обмеження fk_loans_copy.
            book = book_repository.get_book(session, book_id, for_update=True)
            if book is None:
                raise NotFoundError(f"Книгу з id={book_id} не знайдено")
            if book_repository.has_loan_history(session, book_id):
                raise InvalidStateError(
                    "Книга вже видавалася читачам, тому її не можна видалити: "
                    "це знищило б історію видач. Примірники можна списати."
                )

            title = book.title
            author_ids = [link.author_id for link in book.author_links]
            copies_count = len(book.copies)

            book_repository.delete_book(session, book_id)
            removed_authors = (
                book_repository.delete_orphan_authors(session, author_ids)
                if remove_orphan_authors
                else []
            )

        return BookDeletionResult(
            book_id=book_id,
            title=title,
            deleted_copies=copies_count,
            removed_author_ids=removed_authors,
        )


def _join_ids(ids: list[int]) -> str:
    return ", ".join(str(item) for item in ids)
