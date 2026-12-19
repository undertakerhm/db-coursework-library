"""Створення FastAPI-застосунку.

Запуск: uvicorn library.api.main:create_app --factory --host 0.0.0.0 --port 8000
Документація API (Swagger) після запуску: http://localhost:8000/docs
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from library.api.routes import router
from library.clock import Clock, utc_now
from library.db import SessionFactory, create_db_engine, create_session_factory
from library.errors import (
    BusinessRuleError,
    ConcurrentUpdateError,
    ConflictError,
    LibraryError,
    NotFoundError,
    ValidationError,
)
from library.services.analytics_service import AnalyticsService
from library.services.catalog_service import CatalogService
from library.services.circulation_service import CirculationService
from library.services.member_service import MemberService

# Порядок важливий: перевіряється перший відповідний клас.
_STATUS_BY_ERROR: list[tuple[type[LibraryError], int]] = [
    (ValidationError, 422),
    (NotFoundError, 404),
    (ConflictError, 409),
    (ConcurrentUpdateError, 409),
    (BusinessRuleError, 409),
]


async def handle_library_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, LibraryError)
    status = next((code for cls, code in _STATUS_BY_ERROR if isinstance(exc, cls)), 400)
    return JSONResponse(
        status_code=status,
        content={"error": type(exc).__name__, "message": exc.message},
    )


def create_app(session_factory: SessionFactory | None = None, clock: Clock = utc_now) -> FastAPI:
    if session_factory is None:
        session_factory = create_session_factory(create_db_engine())

    app = FastAPI(
        title="Бібліотека",
        description="Облік книжкового фонду, читачів та видач. Курсова робота з баз даних.",
        version="1.0.0",
    )
    app.state.catalog = CatalogService(session_factory, clock)
    app.state.circulation = CirculationService(session_factory, clock)
    app.state.members = MemberService(session_factory, clock)
    app.state.analytics = AnalyticsService(session_factory, clock)
    app.state.session_factory = session_factory

    app.add_exception_handler(LibraryError, handle_library_error)
    app.include_router(router)
    return app
