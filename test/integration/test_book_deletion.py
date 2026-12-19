"""Сценарій жорсткого видалення книги з каскадним видаленням пов'язаних записів."""

from datetime import timedelta

import pytest
from factories import (
    NOW,
    count_rows,
    create_author,
    create_book,
    create_genre,
    create_loan,
    create_member,
    create_reservation,
)
from sqlalchemy import select

from library.errors import InvalidStateError, NotFoundError
from library.models import Author, Book, BookAuthor, BookCopy, Genre, Reservation, book_genres


def test_book_without_history_is_deleted_with_cascade(catalog_service, session_factory):
    genre = create_genre(session_factory, "Детектив")
    own_author = create_author(session_factory, "Агата", "Крісті")
    shared_author = create_author(session_factory, "Артур", "Конан Дойл")
    book = create_book(
        session_factory, copies=3, author_ids=[own_author, shared_author], genre_ids=[genre]
    )
    other = create_book(session_factory, author_ids=[shared_author], genre_ids=[genre])
    member = create_member(session_factory)
    create_reservation(session_factory, book_id=book.id, member_id=member)

    result = catalog_service.delete_book(book.id)

    assert result.book_id == book.id
    assert result.deleted_copies == 3
    # Автор, у якого не лишилося книг, видалений; спільний - ні.
    assert result.removed_author_ids == [own_author]

    with session_factory() as session:
        assert session.get(Book, book.id) is None
        assert session.scalars(select(BookCopy).where(BookCopy.book_id == book.id)).all() == []
        assert session.scalars(select(BookAuthor).where(BookAuthor.book_id == book.id)).all() == []
        assert session.execute(
            select(book_genres).where(book_genres.c.book_id == book.id)
        ).all() == []
        assert session.get(Author, shared_author) is not None
        assert session.get(Book, other.id) is not None
    assert count_rows(session_factory, Reservation) == 0
    # Довідник жанрів не чіпаємо.
    assert count_rows(session_factory, Genre) == 1


def test_orphan_authors_can_be_kept(catalog_service, session_factory):
    author = create_author(session_factory, "Леся", "Українка")
    book = create_book(session_factory, author_ids=[author])

    result = catalog_service.delete_book(book.id, remove_orphan_authors=False)

    assert result.removed_author_ids == []
    assert count_rows(session_factory, Author) == 1


def test_book_with_loan_history_cannot_be_deleted(catalog_service, session_factory):
    book = create_book(session_factory, copies=2)
    member = create_member(session_factory)
    create_loan(
        session_factory,
        member_id=member,
        copy_id=book.copy_ids[0],
        loaned_at=NOW - timedelta(days=60),
        returned_at=NOW - timedelta(days=45),
    )

    with pytest.raises(InvalidStateError, match="історію видач"):
        catalog_service.delete_book(book.id)

    assert count_rows(session_factory, Book) == 1
    assert count_rows(session_factory, BookCopy) == 2


def test_deleting_missing_book_raises_not_found(catalog_service):
    with pytest.raises(NotFoundError):
        catalog_service.delete_book(424242)
