"""Простий запит: пошук книг з фільтрами, сортуванням і пагінацією."""

from datetime import timedelta

import pytest
from factories import NOW, create_author, create_book, create_genre, create_loan, create_member

from library.errors import ValidationError


@pytest.fixture
def catalog(session_factory):
    fantasy = create_genre(session_factory, "Фантастика")
    novel = create_genre(session_factory, "Роман")
    orwell = create_author(session_factory, "Джордж", "Орвелл")
    bradbury = create_author(session_factory, "Рей", "Бредбері")
    books = {
        "1984": create_book(
            session_factory, title="1984", copies=2, author_ids=[orwell], genre_ids=[fantasy, novel]
        ),
        "farm": create_book(
            session_factory, title="Колгосп тварин", author_ids=[orwell], genre_ids=[novel]
        ),
        "451": create_book(
            session_factory,
            title="451 градус за Фаренгейтом",
            author_ids=[bradbury],
            genre_ids=[fantasy],
        ),
        "chronicles": create_book(
            session_factory,
            title="Марсіанські хроніки",
            author_ids=[bradbury],
            genre_ids=[fantasy],
        ),
    }
    return {"fantasy": fantasy, "novel": novel, "books": books}


def test_search_by_title_is_case_insensitive(catalog_service, catalog):
    page = catalog_service.search_books(query="марсіанські")
    assert [item.title for item in page.items] == ["Марсіанські хроніки"]
    assert page.items[0].authors == "Рей Бредбері"


def test_search_by_author_last_name(catalog_service, catalog):
    page = catalog_service.search_books(query="Орвел")
    assert [item.title for item in page.items] == ["1984", "Колгосп тварин"]
    assert page.total == 2


def test_filter_by_genre_sorted_by_title(catalog_service, catalog):
    page = catalog_service.search_books(genre_id=catalog["fantasy"])
    assert [item.title for item in page.items] == [
        "1984",
        "451 градус за Фаренгейтом",
        "Марсіанські хроніки",
    ]


def test_pagination(catalog_service, catalog):
    first = catalog_service.search_books(limit=2, offset=0)
    second = catalog_service.search_books(limit=2, offset=2)

    assert first.total == second.total == 4
    assert len(first.items) == len(second.items) == 2
    assert {i.id for i in first.items}.isdisjoint({i.id for i in second.items})


def test_available_copies_exclude_books_on_loan(catalog_service, catalog, session_factory):
    book = catalog["books"]["1984"]
    member = create_member(session_factory)
    create_loan(
        session_factory, member_id=member, copy_id=book.copy_ids[0], loaned_at=NOW - timedelta(days=2)
    )

    item = catalog_service.search_books(query="1984").items[0]
    assert item.total_copies == 2
    assert item.available_copies == 1


def test_percent_sign_is_not_a_wildcard(catalog_service, catalog, session_factory):
    create_book(session_factory, title="Українська мова на 100%")
    page = catalog_service.search_books(query="100%")
    assert [item.title for item in page.items] == ["Українська мова на 100%"]
    assert catalog_service.search_books(query="%").total == 1


def test_invalid_page_size(catalog_service):
    with pytest.raises(ValidationError):
        catalog_service.search_books(limit=500)
