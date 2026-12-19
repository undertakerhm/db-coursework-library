from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import Row, delete, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from library.models import Author, Book, BookAuthor, BookCopy, Genre, Loan, Publisher, book_genres
from library.statuses import CopyStatus


def contains_pattern(text: str) -> str:
    """Шаблон для ILIKE '%текст%'. Символи % і _ у самому тексті екрануються,
    щоб пошук "100%" не перетворювався на "будь-що"."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def isbn_exists(session: Session, isbn: str) -> bool:
    return bool(session.scalar(select(exists().where(Book.isbn == isbn))))


def find_publisher_by_name(session: Session, name: str) -> Publisher | None:
    return session.scalars(select(Publisher).where(Publisher.name == name)).first()


def get_authors_by_ids(session: Session, author_ids: Sequence[int]) -> list[Author]:
    if not author_ids:
        return []
    return list(session.scalars(select(Author).where(Author.id.in_(author_ids))))


def get_genres_by_ids(session: Session, genre_ids: Sequence[int]) -> list[Genre]:
    if not genre_ids:
        return []
    return list(session.scalars(select(Genre).where(Genre.id.in_(genre_ids))))


def get_book(session: Session, book_id: int, *, for_update: bool = False) -> Book | None:
    stmt = select(Book).where(Book.id == book_id)
    if for_update:
        stmt = stmt.with_for_update()
    return session.scalars(stmt).first()


def get_book_with_details(session: Session, book_id: int) -> Book | None:
    """Книга з авторами, жанрами та примірниками за кілька запитів (selectinload),
    без декартового добутку, який дав би один великий JOIN."""
    stmt = (
        select(Book)
        .where(Book.id == book_id)
        .options(
            selectinload(Book.publisher),
            selectinload(Book.author_links).selectinload(BookAuthor.author),
            selectinload(Book.genres),
            selectinload(Book.copies),
        )
    )
    return session.scalars(stmt).first()


def has_loan_history(session: Session, book_id: int) -> bool:
    stmt = select(
        exists().where(Loan.copy_id == BookCopy.id, BookCopy.book_id == book_id)
    )
    return bool(session.scalar(stmt))


def delete_book(session: Session, book_id: int) -> int:
    """Жорстке видалення. Примірники, зв'язки з авторами та жанрами і
    бронювання видаляє сама база через ON DELETE CASCADE."""
    books = Book.__table__
    result = session.execute(delete(books).where(books.c.id == book_id))
    return result.rowcount


def delete_orphan_authors(session: Session, author_ids: Sequence[int]) -> list[int]:
    """Видаляє авторів зі списку, які більше не пов'язані з жодною книгою."""
    if not author_ids:
        return []
    authors = Author.__table__
    links = BookAuthor.__table__
    stmt = (
        delete(authors)
        .where(
            authors.c.id.in_(author_ids),
            authors.c.id.not_in(select(links.c.author_id)),
        )
        .returning(authors.c.id)
    )
    return sorted(session.execute(stmt).scalars())


def search_books(
    session: Session,
    *,
    query: str | None,
    genre_id: int | None,
    limit: int,
    offset: int,
) -> tuple[list[Row], int]:
    """Пошук книг за назвою або прізвищем автора з пагінацією.

    Повертає сторінку рядків і загальну кількість знайдених книг.
    """
    available_copies = (
        select(func.count(BookCopy.id))
        .where(BookCopy.book_id == Book.id, BookCopy.status == CopyStatus.AVAILABLE)
        .correlate(Book)
        .scalar_subquery()
    )
    total_copies = (
        select(func.count(BookCopy.id))
        .where(BookCopy.book_id == Book.id)
        .correlate(Book)
        .scalar_subquery()
    )

    stmt = select(
        Book.id,
        Book.isbn,
        Book.title,
        Book.publication_year,
        Publisher.name.label("publisher"),
        available_copies.label("available_copies"),
        total_copies.label("total_copies"),
    ).join(Publisher, Book.publisher_id == Publisher.id)

    if query:
        pattern = contains_pattern(query.strip())
        author_matches = exists().where(
            BookAuthor.book_id == Book.id,
            BookAuthor.author_id == Author.id,
            Author.last_name.ilike(pattern),
        )
        stmt = stmt.where(or_(Book.title.ilike(pattern), author_matches))

    if genre_id is not None:
        stmt = stmt.where(
            exists().where(book_genres.c.book_id == Book.id, book_genres.c.genre_id == genre_id)
        )

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.execute(stmt.order_by(Book.title, Book.id).limit(limit).offset(offset)).all()
    return list(rows), total


def get_author_names(session: Session, book_ids: Sequence[int]) -> dict[int, str]:
    """Рядок "Ім'я Прізвище, ..." для кожної книги в порядку авторів."""
    if not book_ids:
        return {}
    stmt = (
        select(BookAuthor.book_id, Author.first_name, Author.last_name)
        .join(Author, BookAuthor.author_id == Author.id)
        .where(BookAuthor.book_id.in_(book_ids))
        .order_by(BookAuthor.book_id, BookAuthor.author_order)
    )
    names: dict[int, list[str]] = {}
    for book_id, first_name, last_name in session.execute(stmt):
        names.setdefault(book_id, []).append(f"{first_name} {last_name}")
    return {book_id: ", ".join(items) for book_id, items in names.items()}
