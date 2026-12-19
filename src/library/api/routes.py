"""Маршрути HTTP API.

Анотації тут обчислюються одразу (без from __future__ import annotations),
бо FastAPI читає їх, щоб зрозуміти, звідки брати параметри запиту.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import text

from library.schemas import (
    ActiveLoanItem,
    BookCreate,
    BookDeletionResult,
    BookDetails,
    BookListItem,
    CheckoutResult,
    FineRead,
    LoanRead,
    MemberCreate,
    MemberDeactivationResult,
    MemberListItem,
    MemberRead,
    MemberSegmentRow,
    MonthlyTrendRow,
    OverdueLoanItem,
    Page,
    ReservationRead,
    ReturnResult,
    TopBookRow,
)
from library.services.analytics_service import AnalyticsService
from library.services.catalog_service import CatalogService
from library.services.circulation_service import CirculationService
from library.services.member_service import MemberService

router = APIRouter()


def _catalog(request: Request) -> CatalogService:
    return request.app.state.catalog


def _circulation(request: Request) -> CirculationService:
    return request.app.state.circulation


def _members(request: Request) -> MemberService:
    return request.app.state.members


def _analytics(request: Request) -> AnalyticsService:
    return request.app.state.analytics


Catalog = Annotated[CatalogService, Depends(_catalog)]
Circulation = Annotated[CirculationService, Depends(_circulation)]
Members = Annotated[MemberService, Depends(_members)]
Analytics = Annotated[AnalyticsService, Depends(_analytics)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class CheckoutRequest(BaseModel):
    member_id: int
    book_ids: list[int]


class ReturnRequest(BaseModel):
    condition: str | None = None


class ExtendRequest(BaseModel):
    expected_version: int


class ReservationRequest(BaseModel):
    member_id: int
    book_id: int


# --- Службові ------------------------------------------------------------------


@router.get("/health", tags=["service"])
def health(request: Request) -> dict[str, str]:
    with request.app.state.session_factory() as session:
        session.execute(text("SELECT 1"))
    return {"status": "ok"}


# --- Каталог ------------------------------------------------------------------


@router.get("/books", tags=["catalog"])
def search_books(
    catalog: Catalog,
    q: str | None = None,
    genre_id: int | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[BookListItem]:
    return catalog.search_books(query=q, genre_id=genre_id, limit=limit, offset=offset)


@router.get("/books/{book_id}", tags=["catalog"])
def get_book(book_id: int, catalog: Catalog) -> BookDetails:
    return catalog.get_book(book_id)


@router.post("/books", status_code=201, tags=["catalog"])
def add_book(body: BookCreate, catalog: Catalog) -> BookDetails:
    return catalog.add_book(body)


@router.delete("/books/{book_id}", tags=["catalog"])
def delete_book(
    book_id: int, catalog: Catalog, remove_orphan_authors: bool = True
) -> BookDeletionResult:
    return catalog.delete_book(book_id, remove_orphan_authors=remove_orphan_authors)


# --- Читачі -------------------------------------------------------------------


@router.get("/members", tags=["members"])
def list_members(
    members: Members, plan: str | None = None, limit: Limit = 20, offset: Offset = 0
) -> Page[MemberListItem]:
    return members.list_members(plan_code=plan, limit=limit, offset=offset)


@router.post("/members", status_code=201, tags=["members"])
def register_member(body: MemberCreate, members: Members) -> MemberRead:
    return members.register_member(body)


@router.get("/members/{member_id}", tags=["members"])
def get_member(member_id: int, members: Members) -> MemberRead:
    return members.get_member(member_id)


@router.delete("/members/{member_id}", tags=["members"])
def deactivate_member(member_id: int, members: Members) -> MemberDeactivationResult:
    return members.deactivate_member(member_id)


@router.get("/members/{member_id}/loans", tags=["members"])
def member_loans(member_id: int, circulation: Circulation) -> list[ActiveLoanItem]:
    return circulation.member_active_loans(member_id)


@router.post("/fines/{fine_id}/pay", tags=["members"])
def pay_fine(fine_id: int, members: Members) -> FineRead:
    return members.pay_fine(fine_id)


# --- Обіг книг ----------------------------------------------------------------


@router.post("/loans/checkout", status_code=201, tags=["circulation"])
def checkout(body: CheckoutRequest, circulation: Circulation) -> CheckoutResult:
    return circulation.checkout(body.member_id, body.book_ids)


@router.get("/loans/overdue", tags=["circulation"])
def overdue_loans(
    circulation: Circulation, limit: Limit = 20, offset: Offset = 0
) -> Page[OverdueLoanItem]:
    return circulation.overdue_loans(limit=limit, offset=offset)


@router.post("/loans/{loan_id}/return", tags=["circulation"])
def return_loan(
    loan_id: int, circulation: Circulation, body: ReturnRequest | None = None
) -> ReturnResult:
    return circulation.return_loan(loan_id, condition=body.condition if body else None)


@router.post("/loans/{loan_id}/extend", tags=["circulation"])
def extend_loan(loan_id: int, body: ExtendRequest, circulation: Circulation) -> LoanRead:
    return circulation.extend_loan(loan_id, expected_version=body.expected_version)


@router.post("/reservations", status_code=201, tags=["circulation"])
def reserve_book(body: ReservationRequest, circulation: Circulation) -> ReservationRead:
    return circulation.reserve_book(body.member_id, body.book_id)


# --- Звіти --------------------------------------------------------------------


@router.get("/reports/top-books", tags=["reports"])
def top_books(
    analytics: Analytics, date_from: date, date_to: date, top_n: int = 3
) -> list[TopBookRow]:
    return analytics.top_books_by_genre(date_from, date_to, top_n)


@router.get("/reports/monthly-trends", tags=["reports"])
def monthly_trends(analytics: Analytics, date_from: date, date_to: date) -> list[MonthlyTrendRow]:
    return analytics.monthly_loan_trends(date_from, date_to)


@router.get("/reports/member-segments", tags=["reports"])
def member_segments(
    analytics: Analytics, date_from: date, date_to: date, min_loans: int = 1
) -> list[MemberSegmentRow]:
    return analytics.member_segments(date_from, date_to, min_loans)
