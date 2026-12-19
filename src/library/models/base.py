from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Базовий клас моделей.

    Таблиці створюють SQL-міграції (каталог migrations/), моделі лише
    описують уже наявну схему для ORM. Тому create_all() у проєкті не
    викликається.
    """
