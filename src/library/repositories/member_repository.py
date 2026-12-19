from __future__ import annotations

from sqlalchemy import Row, exists, func, select
from sqlalchemy.orm import Session

from library.models import Member, MembershipPlan


def get_member(
    session: Session,
    member_id: int,
    *,
    for_update: bool = False,
) -> Member | None:
    stmt = select(Member).where(Member.id == member_id)
    if for_update:
        # Блокується лише рядок members. План читається окремим запитом:
        # PostgreSQL не дозволяє FOR UPDATE разом із LEFT JOIN, який
        # генерує жадібне завантаження зв'язків.
        stmt = stmt.with_for_update()
    return session.scalars(stmt).first()


def get_plan_by_code(session: Session, code: str) -> MembershipPlan | None:
    return session.scalars(select(MembershipPlan).where(MembershipPlan.code == code)).first()


def active_email_exists(session: Session, email: str) -> bool:
    stmt = select(
        exists().where(func.lower(Member.email) == email.lower(), Member.deleted_at.is_(None))
    )
    return bool(session.scalar(stmt))


def list_active_members(
    session: Session,
    *,
    plan_code: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Row], int]:
    """Активні читачі (без м'яко видалених) за алфавітом з пагінацією."""
    stmt = (
        select(
            Member.id,
            Member.card_number,
            Member.first_name,
            Member.last_name,
            Member.email,
            MembershipPlan.code.label("plan_code"),
            Member.registered_at,
        )
        .join(MembershipPlan, Member.plan_id == MembershipPlan.id)
        .where(Member.deleted_at.is_(None))
    )
    if plan_code is not None:
        stmt = stmt.where(MembershipPlan.code == plan_code)

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.execute(
        stmt.order_by(Member.last_name, Member.first_name, Member.id).limit(limit).offset(offset)
    ).all()
    return list(rows), total
