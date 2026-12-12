import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from app.acquisition import router as acquisition_router
from app.ai import router as ai_router
from app.analytics import router as analytics_router
from app.config import Settings
from app.data_studio import router as data_router
from app.database import isolated_runtime, make_engine, query
from app.email_delivery import delivery_configured
from app.errors import ErrorResponse, error_response, http_error, validation_error
from app.identity import router as identity_router
from app.integrations import router as integration_router
from app.intelligence import router as intelligence_router
from app.profiles import router as profile_router
from app.rag import router as rag_router
from app.rag_chat import router as chat_router
from app.reports import router as reports_router

logger = logging.getLogger("app.requests")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    if "*" in settings.cors_origins:
        raise ValueError("CORS origins must be explicit")
    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if app.state.engine is not None:
                app.state.engine.dispose()

    app = FastAPI(lifespan=lifespan, title="business-intelligence-platform", version="0.1.0", responses={
        422: {"model": ErrorResponse, "description": "Validation failed"},
        503: {"model": ErrorResponse, "description": "Dependency unavailable"},
    })
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url) if settings.database_url else None
    app.include_router(identity_router)
    app.include_router(data_router)
    app.include_router(profile_router)
    app.include_router(analytics_router)
    app.include_router(intelligence_router)
    app.include_router(ai_router)
    app.include_router(acquisition_router)
    app.include_router(reports_router)
    app.include_router(rag_router)
    app.include_router(chat_router)
    app.include_router(integration_router)

    @app.exception_handler(PoolTimeout)
    @app.exception_handler(OperationalError)
    async def database_unavailable(request: Request, exc: OperationalError | PoolTimeout):
        return error_response(request, 503, "Database unavailable")

    @app.get("/ready", tags=["Operations"])
    def ready(request: Request):
        if app.state.engine is None:
            return error_response(request, 503, "Database unavailable")
        try:
            with app.state.engine.connect() as conn:
                if not isolated_runtime(conn):
                    return error_response(request, 503, "Workspace isolation unavailable")
                # Resolve schema and SELECT privileges without scanning tenant data.
                query(conn, """
                    SELECT w.id, t.*, p.superseded_at, c.id, a.mapping
                    FROM workspaces w, email_verification_tokens t,
                         rag_policies p, analyst_conversations c, analysis_profiles a
                    WHERE false
                """)
        except ProgrammingError as exc:
            if getattr(exc.orig, "sqlstate", None) not in {"42P01", "42501", "42703"}:
                raise
            return error_response(request, 503, "Database schema or runtime grants unavailable")
        if settings.require_verified_email and not delivery_configured(settings):
            return error_response(request, 503, "Identity email delivery unavailable")
        return {"status": "ready"}

    @app.middleware("http")
    async def request_controls(request: Request, call_next):
        started = time.monotonic()
        request_id = str(uuid4())
        request.state.request_id = request_id
        try:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > settings.max_request_bytes:
                    response = error_response(request, 413, "Request too large")
                    break
                body.extend(chunk)
            else:
                request._body = bytes(body)
                response = await call_next(request)
        except ClientDisconnect:
            response = error_response(request, 400, "Client disconnected")
        except Exception as exc:
            logger.error("request id=%s error_type=%s", request_id, type(exc).__name__)
            response = error_response(request, 500, "Internal server error")
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        if settings.environment == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        logger.info(
            "request id=%s method=%s status=%s duration_ms=%.1f",
            request_id, request.method, response.status_code,
            (time.monotonic() - started) * 1000,
        )
        return response

    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Request-ID"],
    )

    @app.get("/health", tags=["Operations"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
