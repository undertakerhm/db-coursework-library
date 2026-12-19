"""Сценарій створення: надходження нової книги разом з авторами, жанрами та примірниками."""

from decimal import Decimal

import pytest
from factories import count_rows, create_author, create_book, create_genre, make_isbn

from library.errors import ConflictError, NotFoundError, ValidationError
from library.models import Author, Book, BookCopy, Publisher
from library.repositories import book_repository
from library.schemas import BookCreate, NewAuthor


def build_request(**overrides) -> BookCreate:
    data = {
        "isbn": make_isbn(),
        "title": "Місто",
        "publication_year": 2021,
        "page_count": 320,
        "publisher_name": "Віхола",
        "publisher_city": "Київ",
        "copies_count": 2,
        "copy_price": Decimal("280.00"),
    }
    data.update(overrides)
    return BookCreate.model_validate(data)


def test_book_is_created_with_all_related_entities(catalog_service, session_factory):
    novel = create_genre(session_factory, "Роман")
    classic = create_genre(session_factory, "Класика")
    existing_author = create_author(session_factory, "Валер'ян", "Підмогильний")

    details = catalog_service.add_book(
        build_request(
            title="  Місто ",
            author_ids=[existing_author],
            new_authors=[NewAuthor(first_name="Юрій", last_name="Шевельов", birth_year=1908)],
            genre_ids=[novel, classic],
            copies_count=3,
        )
    )

    assert details.id is not None
    assert details.title == "Місто"
    assert details.publisher == "Віхола"
    assert [(a.last_name, a.order) for a in details.authors] == [
        ("Підмогильний", 1),
        ("Шевельов", 2),
    ]
    assert details.genres == ["Класика", "Роман"]
    assert len(details.copies) == 3
    assert all(copy.status == "available" for copy in details.copies)
    inventory_numbers = {copy.inventory_number for copy in details.copies}
    assert len(inventory_numbers) == 3
    assert all(number.startswith("INV-") for number in inventory_numbers)

    # Повертається те саме, що реально збережено в базі.
    assert catalog_service.get_book(details.id) == details
    assert count_rows(session_factory, Author) == 2
    assert count_rows(session_factory, Publisher) == 1


def test_isbn_is_stored_without_hyphens(catalog_service, session_factory):
    genre = create_genre(session_factory, "Поезія")
    details = catalog_service.add_book(
        build_request(
            isbn="978-617-000-999-9",
            new_authors=[NewAuthor(first_name="Ліна", last_name="Костенко")],
            genre_ids=[genre],
        )
    )
    assert details.isbn == "9786170009999"


def test_existing_publisher_is_reused(catalog_service, session_factory):
    genre = create_genre(session_factory, "Роман")
    author = create_author(session_factory)

    catalog_service.add_book(build_request(author_ids=[author], genre_ids=[genre]))
    catalog_service.add_book(build_request(author_ids=[author], genre_ids=[genre], title="Інша"))

    assert count_rows(session_factory, Publisher) == 1
    assert count_rows(session_factory, Book) == 2


def test_duplicate_isbn_is_rejected_without_partial_changes(catalog_service, session_factory):
    genre = create_genre(session_factory, "Роман")
    existing = create_book(session_factory, copies=1)
    with session_factory() as session:
        isbn = session.get(Book, existing.id).isbn
    hyphenated = f"{isbn[:3]}-{isbn[3:6]}-{isbn[6:12]}-{isbn[12]}"

    with pytest.raises(ConflictError, match="ISBN"):
        catalog_service.add_book(
            build_request(
                isbn=hyphenated,
                publisher_name="Нове видавництво",
                new_authors=[NewAuthor(first_name="Новий", last_name="Автор")],
                genre_ids=[genre],
            )
        )

    assert count_rows(session_factory, Book) == 1
    assert count_rows(session_factory, BookCopy) == 1
    assert count_rows(session_factory, Author) == 1  # лише автор з create_book
    assert count_rows(session_factory, Publisher) == 1


def test_unknown_genre_rolls_back_everything(catalog_service, session_factory):
    with pytest.raises(NotFoundError, match="жанрів"):
        catalog_service.add_book(
            build_request(
                new_authors=[NewAuthor(first_name="Сергій", last_name="Жадан")],
                genre_ids=[999],
            )
        )

    assert count_rows(session_factory, Book) == 0
    assert count_rows(session_factory, Author) == 0
    assert count_rows(session_factory, Publisher) == 0


def test_unknown_author_is_reported(catalog_service, session_factory):
    genre = create_genre(session_factory, "Роман")
    with pytest.raises(NotFoundError, match="авторів"):
        catalog_service.add_book(build_request(author_ids=[12345], genre_ids=[genre]))


def test_database_constraint_violation_rolls_back_transaction(
    catalog_service, session_factory, monkeypatch
):
    """Імітуємо гонку: попередня перевірка ISBN "не встигла" побачити книгу,
    і порушення виявляє вже обмеження uq_books_isbn у базі під час flush."""
    genre = create_genre(session_factory, "Роман")
    existing = create_book(session_factory)
    with session_factory() as session:
        isbn = session.get(Book, existing.id).isbn

    monkeypatch.setattr(book_repository, "isbn_exists", lambda session, value: False)

    with pytest.raises(ConflictError):
        catalog_service.add_book(
            build_request(
                isbn=isbn,
                publisher_name="Видавництво, якого ще немає",
                new_authors=[NewAuthor(first_name="Оксана", last_name="Забужко")],
                genre_ids=[genre],
            )
        )

    # Видавництво та автор були вставлені до помилки, але ROLLBACK їх прибрав.
    assert count_rows(session_factory, Publisher) == 1
    assert count_rows(session_factory, Author) == 1
    assert count_rows(session_factory, Book) == 1


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"isbn": "123"}, "ISBN"),
        ({"title": "   "}, "Назва"),
        ({"publication_year": 1200}, "Рік видання"),
        ({"copies_count": 0}, "примірників"),
        ({"genre_ids": []}, "жанр"),
        ({"new_authors": [], "author_ids": []}, "автор"),
        ({"author_ids": [1, 1]}, "повтори"),
    ],
)
def test_invalid_data_is_rejected_before_insert(catalog_service, session_factory, overrides, message):
    data = {"new_authors": [NewAuthor(first_name="Іван", last_name="Франко")], "genre_ids": [1]}
    data.update(overrides)
    with pytest.raises(ValidationError, match=message):
        catalog_service.add_book(build_request(**data))
    assert count_rows(session_factory, Book) == 0
