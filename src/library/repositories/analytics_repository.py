"""Аналітичні запити.

Тут свідомо використано SQL через text(), а не конструктор запитів ORM:
запити з CTE та віконними функціями так легше читати, перевіряти в DBeaver
і пояснювати в документації (docs/queries.md). Значення передаються лише
через іменовані параметри (:date_from тощо), тому SQL-ін'єкція неможлива.

Приведення типів записано як CAST(:param AS type), а не :param::type,
бо в text() конструкція "::" після параметра ламає його розпізнавання.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

# Бізнес-питання: які книги найпопулярніші в кожному жанрі за період
# і яку частку видач жанру вони забирають?
TOP_BOOKS_BY_GENRE = text(
    """
WITH book_loans AS (
    SELECT c.book_id,
           COUNT(*) AS loans_count
    FROM loans l
    JOIN book_copies c ON c.id = l.copy_id
    WHERE l.loaned_at >= CAST(:date_from AS timestamptz)
      AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY c.book_id
),
ranked AS (
    SELECT g.name AS genre,
           b.id AS book_id,
           b.title,
           bl.loans_count,
           DENSE_RANK() OVER (PARTITION BY g.id ORDER BY bl.loans_count DESC) AS rank_in_genre,
           ROUND(100.0 * bl.loans_count / SUM(bl.loans_count) OVER (PARTITION BY g.id), 1)
               AS share_of_genre_pct
    FROM book_loans bl
    JOIN books b ON b.id = bl.book_id
    JOIN book_genres bg ON bg.book_id = b.id
    JOIN genres g ON g.id = bg.genre_id
)
SELECT r.genre,
       r.rank_in_genre,
       r.book_id,
       r.title,
       (SELECT string_agg(a.first_name || ' ' || a.last_name, ', ' ORDER BY ba.author_order)
        FROM book_authors ba
        JOIN authors a ON a.id = ba.author_id
        WHERE ba.book_id = r.book_id) AS authors,
       r.loans_count,
       r.share_of_genre_pct
FROM ranked r
WHERE r.rank_in_genre <= :top_n
ORDER BY r.genre, r.rank_in_genre, r.title
"""
)

# Бізнес-питання: як змінюється кількість видач від місяця до місяця,
# скільки читачів активні і чи зростає кількість прострочень?
MONTHLY_LOAN_TRENDS = text(
    """
WITH months AS (
    SELECT generate_series(
               date_trunc('month', CAST(:date_from AS timestamptz)),
               date_trunc('month', CAST(:date_to AS timestamptz) - interval '1 microsecond'),
               interval '1 month'
           ) AS month_start
),
monthly AS (
    SELECT m.month_start,
           COUNT(l.id) AS loans_count,
           COUNT(DISTINCT l.member_id) AS active_readers,
           ROUND(AVG(EXTRACT(EPOCH FROM l.returned_at - l.loaned_at) / 86400), 1) AS avg_days_held,
           COUNT(l.id) FILTER (WHERE l.returned_at > l.due_at) AS late_returns
    FROM months m
    LEFT JOIN loans l
           ON l.loaned_at >= m.month_start
          AND l.loaned_at <  m.month_start + interval '1 month'
          AND l.loaned_at >= CAST(:date_from AS timestamptz)
          AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY m.month_start
)
SELECT to_char(month_start, 'YYYY-MM') AS month,
       loans_count,
       active_readers,
       avg_days_held,
       late_returns,
       loans_count - LAG(loans_count) OVER w AS change_vs_prev,
       ROUND(100.0 * (loans_count - LAG(loans_count) OVER w)
             / NULLIF(LAG(loans_count) OVER w, 0), 1) AS change_pct,
       ROUND(AVG(loans_count) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 1) AS moving_avg_3m
FROM monthly
WINDOW w AS (ORDER BY month_start)
ORDER BY month_start
"""
)

# Бізнес-питання: хто з читачів найактивніший, хто регулярно порушує терміни
# і як активність пов'язана з дисципліною та штрафами?
MEMBER_SEGMENTS = text(
    """
WITH member_loans AS (
    SELECT m.id AS member_id,
           m.card_number,
           m.first_name || ' ' || m.last_name AS full_name,
           p.name AS plan,
           COUNT(l.id) AS loans_count,
           COUNT(l.id) FILTER (
               WHERE l.returned_at > l.due_at
                  OR (l.returned_at IS NULL AND l.due_at < CAST(:as_of AS timestamptz))
           ) AS late_count,
           ROUND(AVG(EXTRACT(EPOCH FROM l.returned_at - l.loaned_at) / 86400), 1) AS avg_days_held
    FROM members m
    JOIN membership_plans p ON p.id = m.plan_id
    JOIN loans l ON l.member_id = m.id
    WHERE m.deleted_at IS NULL
      AND l.loaned_at >= CAST(:date_from AS timestamptz)
      AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY m.id, m.card_number, m.first_name, m.last_name, p.name
    HAVING COUNT(l.id) >= :min_loans
),
member_fines AS (
    SELECT l.member_id,
           SUM(f.amount) AS fines_total
    FROM fines f
    JOIN loans l ON l.id = f.loan_id
    WHERE l.loaned_at >= CAST(:date_from AS timestamptz)
      AND l.loaned_at <  CAST(:date_to AS timestamptz)
    GROUP BY l.member_id
),
scored AS (
    SELECT ml.*,
           COALESCE(mf.fines_total, 0) AS fines_total,
           ROUND(100.0 * ml.late_count / ml.loans_count, 1) AS late_rate_pct,
           NTILE(4) OVER (ORDER BY ml.loans_count DESC, ml.member_id) AS activity_quartile
    FROM member_loans ml
    LEFT JOIN member_fines mf ON mf.member_id = ml.member_id
)
SELECT member_id,
       card_number,
       full_name,
       plan,
       loans_count,
       late_count,
       late_rate_pct,
       avg_days_held,
       fines_total,
       activity_quartile,
       CASE
           WHEN late_rate_pct >= 30 THEN 'Часто порушує терміни'
           WHEN activity_quartile = 1 THEN 'Найактивніший'
           WHEN activity_quartile = 4 THEN 'Епізодичний'
           ELSE 'Постійний'
       END AS segment
FROM scored
ORDER BY loans_count DESC, late_rate_pct, member_id
"""
)


def top_books_by_genre(
    session: Session, *, date_from: datetime, date_to: datetime, top_n: int
) -> Sequence[RowMapping]:
    params = {"date_from": date_from, "date_to": date_to, "top_n": top_n}
    return session.execute(TOP_BOOKS_BY_GENRE, params).mappings().all()


def monthly_loan_trends(
    session: Session, *, date_from: datetime, date_to: datetime
) -> Sequence[RowMapping]:
    params = {"date_from": date_from, "date_to": date_to}
    return session.execute(MONTHLY_LOAN_TRENDS, params).mappings().all()


def member_segments(
    session: Session, *, date_from: datetime, date_to: datetime, as_of: datetime, min_loans: int
) -> Sequence[RowMapping]:
    params = {"date_from": date_from, "date_to": date_to, "as_of": as_of, "min_loans": min_loans}
    return session.execute(MEMBER_SEGMENTS, params).mappings().all()
