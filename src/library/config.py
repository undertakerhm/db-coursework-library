"""Налаштування підключення до бази даних.

Значення читаються зі змінних середовища, тому одна й та сама збірка
працює і в Docker, і при локальному запуску (наприклад, поруч з DBeaver).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Settings:
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "library"
    db_user: str = "library"
    db_password: str = "library"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            db_host=os.getenv("DB_HOST", cls.db_host),
            db_port=int(os.getenv("DB_PORT", str(cls.db_port))),
            db_name=os.getenv("DB_NAME", cls.db_name),
            db_user=os.getenv("DB_USER", cls.db_user),
            db_password=os.getenv("DB_PASSWORD", cls.db_password),
        )

    def with_database(self, db_name: str) -> Settings:
        """Ті самі параметри, але інша база (використовується для тестової БД)."""
        return replace(self, db_name=db_name)
