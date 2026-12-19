"""Об'єкти передачі даних між сервісами та API.

Сервіси приймають і повертають саме ці моделі, а не ORM-об'єкти: так
відповідь не залежить від відкритої сесії і її легко серіалізувати в JSON.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# --- Каталог -----------------------------------------------------------------


class NewAuthor(BaseModel):
    first_name: str
    last_name: str
    birth_year: int | None = None
    country: str | None = None


class BookCreate(BaseModel):
    isbn: str
    title: str
    publication_year: int
    page_count: int
    language: str = "uk"
    description: str | None = None
    publisher_name: str
    publisher_city: str | None = None
    author_ids: list[int] = Field(default_factory=list)
    new_authors: list[NewAuthor] = Field(default_factory=list)
    genre_ids: list[int] = Field(default_factory=list)
    copies_count: int = 1
    copy_price: Decimal | None = None


class BookAuthorRead(BaseModel):
    id: int
    first_name: str
    last_name: str
    order: int


class CopyRead(BaseModel):
    id: int
    inventory_number: str
    status: str
    condition: str


class BookDetails(BaseModel):
    id: int
    isbn: str
    title: str
    publication_year: int
    page_count: int
    language: str
    description: str | None
    publisher: str
    authors: list[BookAuthorRead]
    genres: list[str]
    copies: list[CopyRead]


class BookListItem(BaseModel):
    id: int
    isbn: str
    title: str
    publication_year: int
    publisher: str
    authors: str
    available_copies: int
    total_copies: int


class BookDeletionResult(BaseModel):
    book_id: int
    title: str
    deleted_copies: int
    removed_author_ids: list[int]


# --- Читачі ------------------------------------------------------------------


class MemberCreate(BaseModel):
    first_name: str
    last_name: str
    email: str
    phone: str | None = None
    birth_date: date | None = None
    plan_code: str = "standard"


class MemberRead(BaseModel):
    id: int
    card_number: str
    first_name: str
    last_name: str
    email: str
    phone: str | None
    plan_code: str
    registered_at: datetime
    deleted_at: datetime | None
    is_active: bool


class MemberDeactivationResult(BaseModel):
    member: MemberRead
    cancelled_reservations: int


class MemberListItem(BaseModel):
    id: int
    card_number: str
    full_name: str
    email: str
    plan_code: str
    registered_at: datetime


# --- Обіг книг ---------------------------------------------------------------


class LoanRead(BaseModel):
    id: int
    member_id: int
    copy_id: int
    inventory_number: str
    book_id: int
    book_title: str
    loaned_at: datetime
    due_at: datetime
    returned_at: datetime | None
    status: str
    renewals_count: int
    version: int


class CheckoutResult(BaseModel):
    member_id: int
    loans: list[LoanRead]


class FineRead(BaseModel):
    id: int
    loan_id: int
    reason: str
    amount: Decimal
    issued_at: datetime
    paid_at: datetime | None


class ReturnResult(BaseModel):
    loan: LoanRead
    fines: list[FineRead]
    copy_status: str
    reserved_for_member_id: int | None


class ReservationRead(BaseModel):
    id: int
    book_id: int
    member_id: int
    status: str
    created_at: datetime
    copy_id: int | None
    ready_until: datetime | None


class ActiveLoanItem(BaseModel):
    loan_id: int
    book_title: str
    inventory_number: str
    loaned_at: datetime
    due_at: datetime
    renewals_count: int
    version: int
    is_overdue: bool


class OverdueLoanItem(BaseModel):
    loan_id: int
    member_id: int
    card_number: str
    member_name: str
    email: str
    book_title: str
    inventory_number: str
    due_at: datetime
    days_overdue: int


# --- Аналітика ---------------------------------------------------------------


class TopBookRow(BaseModel):
    genre: str
    rank_in_genre: int
    book_id: int
    title: str
    authors: str
    loans_count: int
    share_of_genre_pct: Decimal


class MonthlyTrendRow(BaseModel):
    month: str
    loans_count: int
    active_readers: int
    avg_days_held: Decimal | None
    late_returns: int
    change_vs_prev: int | None
    change_pct: Decimal | None
    moving_avg_3m: Decimal


class MemberSegmentRow(BaseModel):
    member_id: int
    card_number: str
    full_name: str
    plan: str
    loans_count: int
    late_count: int
    late_rate_pct: Decimal
    avg_days_held: Decimal | None
    fines_total: Decimal
    activity_quartile: int
    segment: str
