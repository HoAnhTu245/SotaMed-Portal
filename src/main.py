"""FastAPI application entry point for SotaMed Portal."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.admin import router as admin_router
from src.api.assistant import router as assistant_router
from src.api.external_rx import router as external_rx_router
from src.api.phi_requests import router as phi_requests_router
from src.api.summary import router as summary_router
from src.auth.routes import router as auth_router
from src.config import get_settings
from src.db import check_db
from src.ehr.routes import router as ehr_router


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.3.0",
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        redoc_url="/redoc" if settings.APP_ENV != "production" else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        # Zero-PHI: never leak raw tracebacks or internal details in HTTP error payloads.
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error"},
        )

    @app.get("/health", tags=["health"])
    @app.get("/api/v1/health", tags=["health"])
    def health() -> JSONResponse:
        db_ok = check_db()
        code = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(
            status_code=code,
            content={
                "status": "ok" if db_ok else "error",
                "env": settings.APP_ENV,
                "db": "ok" if db_ok else "down",
            },
        )

    app.include_router(auth_router)
    app.include_router(ehr_router)
    app.include_router(summary_router)
    app.include_router(assistant_router)
    app.include_router(external_rx_router)
    app.include_router(phi_requests_router)
    app.include_router(admin_router)
    return app


app = create_app()
