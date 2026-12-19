"""Перетворення ORM-об'єктів на схеми відповіді. Викликається всередині
транзакції, поки сесія ще відкрита і ліниві зв'язки можна дочитати."""

from __future__ import annotations

from library.models import Book, Fine, Loan, Member, Reservation
from library.schemas import (
    BookAuthorRead,
    BookDetails,
    CopyRead,
    FineRead,
    LoanRead,
    MemberRead,
    ReservationRead,
)


def book_details(book: Book) -> BookDetails:
    return BookDetails(
        id=book.id,
        isbn=book.isbn,
        title=book.title,
        publication_year=book.publication_year,
        page_count=book.page_count,
        language=book.language,
        description=book.description,
        publisher=book.publisher.name,
        authors=[
            BookAuthorRead(
                id=link.author.id,
                first_name=link.author.first_name,
                last_name=link.author.last_name,
                order=link.author_order,
            )
            for link in sorted(book.author_links, key=lambda item: item.author_order)
        ],
        genres=sorted(genre.name for genre in book.genres),
        copies=[
            CopyRead(
                id=copy.id,
                inventory_number=copy.inventory_number,
                status=copy.status,
                condition=copy.condition,
            )
            for copy in sorted(book.copies, key=lambda item: item.id)
        ],
    )


def loan_read(loan: Loan) -> LoanRead:
    return LoanRead(
        id=loan.id,
        member_id=loan.member_id,
        copy_id=loan.copy_id,
        inventory_number=loan.copy.inventory_number,
        book_id=loan.copy.book_id,
        book_title=loan.copy.book.title,
        loaned_at=loan.loaned_at,
        due_at=loan.due_at,
        returned_at=loan.returned_at,
        status=loan.status,
        renewals_count=loan.renewals_count,
        version=loan.version,
    )


def fine_read(fine: Fine) -> FineRead:
    return FineRead(
        id=fine.id,
        loan_id=fine.loan_id,
        reason=fine.reason,
        amount=fine.amount,
        issued_at=fine.issued_at,
        paid_at=fine.paid_at,
    )


def member_read(member: Member) -> MemberRead:
    return MemberRead(
        id=member.id,
        card_number=member.card_number,
        first_name=member.first_name,
        last_name=member.last_name,
        email=member.email,
        phone=member.phone,
        plan_code=member.plan.code,
        registered_at=member.registered_at,
        deleted_at=member.deleted_at,
        is_active=member.is_active,
    )


def reservation_read(reservation: Reservation) -> ReservationRead:
    return ReservationRead(
        id=reservation.id,
        book_id=reservation.book_id,
        member_id=reservation.member_id,
        status=reservation.status,
        created_at=reservation.created_at,
        copy_id=reservation.copy_id,
        ready_until=reservation.ready_until,
    )
