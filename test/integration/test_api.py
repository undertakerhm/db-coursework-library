"""Перевірка HTTP API: маршрути викликають сервіси, а помилки мають правильні статуси."""

from datetime import timedelta

import pytest
from factories import NOW, create_book, create_genre, create_loan, create_member, make_isbn
from fastapi.testclient import TestClient

from library.api.main import create_app


@pytest.fixture
def client(session_factory, clock):
    return TestClient(create_app(session_factory, clock))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_and_read_book(client, session_factory):
    genre = create_genre(session_factory, "Роман")
    payload = {
        "isbn": make_isbn(),
        "title": "Тигролови",
        "publication_year": 2021,
        "page_count": 288,
        "publisher_name": "Фоліо",
        "new_authors": [{"first_name": "Іван", "last_name": "Багряний"}],
        "genre_ids": [genre],
        "copies_count": 2,
    }

    created = client.post("/books", json=payload)
    assert created.status_code == 201
    book_id = created.json()["id"]

    response = client.get(f"/books/{book_id}")
    assert response.status_code == 200
    assert response.json()["authors"][0]["last_name"] == "Багряний"
    assert len(response.json()["copies"]) == 2

    duplicate = client.post("/books", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"] == "ConflictError"


def test_validation_and_not_found_statuses(client):
    invalid = client.post(
        "/books",
        json={
            "isbn": "123",
            "title": "Х",
            "publication_year": 2020,
            "page_count": 10,
            "publisher_name": "Х",
            "genre_ids": [1],
            "author_ids": [1],
        },
    )
    assert invalid.status_code == 422
    assert "ISBN" in invalid.json()["message"]

    assert client.get("/books/999").status_code == 404
    assert client.get("/books", params={"limit": 0}).status_code == 422


def test_checkout_return_and_extend_flow(client, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory, copies=1)
    other = create_member(session_factory)

    checkout = client.post("/loans/checkout", json={"member_id": member, "book_ids": [book.id]})
    assert checkout.status_code == 201
    loan = checkout.json()["loans"][0]

    busy = client.post("/loans/checkout", json={"member_id": other, "book_ids": [book.id]})
    assert busy.status_code == 409
    assert busy.json()["error"] == "BookUnavailableError"

    extended = client.post(f"/loans/{loan['id']}/extend", json={"expected_version": loan["version"]})
    assert extended.status_code == 200
    stale = client.post(f"/loans/{loan['id']}/extend", json={"expected_version": loan["version"]})
    assert stale.status_code == 409
    assert stale.json()["error"] == "ConcurrentUpdateError"

    returned = client.post(f"/loans/{loan['id']}/return", json={"condition": "worn"})
    assert returned.status_code == 200
    assert returned.json()["copy_status"] == "available"

    assert client.post("/loans/999/return").status_code == 404


def test_member_endpoints(client, session_factory):
    created = client.post(
        "/members",
        json={"first_name": "Ірина", "last_name": "Бондаренко", "email": "iryna@example.com"},
    )
    assert created.status_code == 201
    member_id = created.json()["id"]

    assert client.get("/members").json()["total"] == 1
    assert client.delete(f"/members/{member_id}").status_code == 200
    assert client.get("/members").json()["total"] == 0
    assert client.get(f"/members/{member_id}").json()["is_active"] is False


def test_reports(client, session_factory):
    member = create_member(session_factory)
    book = create_book(session_factory)
    create_loan(session_factory, member_id=member, copy_id=book.copy_ids[0],
                loaned_at=NOW - timedelta(days=40), returned_at=NOW - timedelta(days=30))
    period = {"date_from": "2026-01-01", "date_to": "2026-05-31"}

    trends = client.get("/reports/monthly-trends", params=period)
    assert trends.status_code == 200
    assert [row["month"] for row in trends.json()] == [
        "2026-01", "2026-02", "2026-03", "2026-04", "2026-05"
    ]
    assert client.get("/reports/member-segments", params=period).json()[0]["member_id"] == member
    assert client.get("/reports/top-books", params=period).status_code == 200

    overdue = client.get("/loans/overdue")
    assert overdue.status_code == 200 and overdue.json()["total"] == 0
