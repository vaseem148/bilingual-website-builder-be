"""FastAPI application factory and lifespan.

Startup order: resolve the database (embedded Postgres in dev when DATABASE_URL is unset) ->
run migrations (advisory-locked) -> seed demo data if the database is empty -> start the realtime
listener -> start the job runner. Shutdown reverses it.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from app.ai.claude import ClientFactory
from app.ai.router import router as ai_router
from app.ai.services import AiServices
from app.core.config import Settings, get_settings
from app.core.db import Database, resolve_database_url
from app.core.errors import install_error_handlers
from app.core.jobs import JobRunner
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.migrate import upgrade_to_head
from app.core.ratelimit import RateLimiter
from app.core.realtime import RealtimeHub
from app.modules.auth.router import router as auth_router
from app.modules.insights.router import router as insights_router
from app.modules.media.router import router as media_router
from app.modules.public.router import router as public_router
from app.modules.publishing.router import router as publishing_router
from app.modules.realtime.router import router as realtime_router
from app.modules.sites.router import router as sites_router
from app.modules.workspaces.router import router as workspaces_router
from app.seed.runner import seed_if_empty
from app.tasks import register_tasks

log = structlog.get_logger("app")

DESCRIPTION = """
Bilingual (English / Arabic) website builder for GCC small businesses.

* **Pages** are typed block documents; every visible string is `{en, ar, enStatus, arStatus}`.
* **Autosave** is optimistic: `PUT /api/pages/{id}/draft` with `baseRevision`; a stale save gets
  `409 REVISION_CONFLICT` with the current revision.
* **Publish** snapshots the site into an immutable, content-hashed version (idempotent); rollback
  re-points the live version.
* **Realtime**: `GET /api/ws?ticket=...` (WebSocket, ticket from `POST /api/ws/ticket`) for
  presence and "page saved" events, fanned out with Postgres LISTEN/NOTIFY.
* Errors look like `{"error": {"code", "message", "details"}}`.
"""


def create_app(
    settings: Settings | None = None, *, ai_client_factory: ClientFactory | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, json=settings.json_logs)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        urls = await asyncio.to_thread(resolve_database_url, settings)
        await asyncio.to_thread(upgrade_to_head, urls.sqlalchemy)
        db = Database(urls, pool_size=settings.db_pool_size, max_overflow=settings.db_max_overflow)
        hub = RealtimeHub(urls.asyncpg)
        app.state.db = db
        app.state.hub = hub
        await hub.start()
        if settings.seed_on_empty:
            await seed_if_empty(db, settings)
        runner: JobRunner | None = None
        if settings.run_jobs:
            runner = JobRunner(
                db,
                poll_seconds=settings.worker_poll_seconds,
                tick_seconds=settings.scheduler_interval_seconds,
            )
            register_tasks(runner, db, settings, app.state.ai)
            await runner.start()
        app.state.runner = runner
        log.info(
            "startup_complete",
            env=settings.env,
            jobs=runner is not None,
            realtime=hub.listening,
            ai=app.state.ai.claude.enabled,
        )
        try:
            yield
        finally:
            if runner is not None:
                await runner.stop()
            await hub.stop()
            await db.dispose()

    app = FastAPI(
        title="Safha API",
        version=settings.app_version,
        description=DESCRIPTION,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.limiter = RateLimiter(enabled=settings.rate_limit_enabled)
    app.state.ai = AiServices.create(settings, ai_client_factory)
    app.state.runner = None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "If-None-Match", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After", "ETag"],
    )
    # Added last = outermost: every response (CORS preflights and errors too) gets a request ID.
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)

    for router in (
        auth_router,
        workspaces_router,
        sites_router,
        publishing_router,
        media_router,
        insights_router,
        public_router,
        ai_router,
        realtime_router,
    ):
        app.include_router(router, prefix="/api")

    @app.get("/api/health", tags=["ops"])
    async def health(request: Request) -> JSONResponse:
        """Liveness + readiness: database reachable, migration revision, realtime listener."""
        body: dict[str, Any] = {
            "status": "ok",
            "version": settings.app_version,
            "env": settings.env,
            "serverTime": datetime.now(UTC).isoformat(),
        }
        try:
            db: Database = request.app.state.db
            async with db.session() as session:
                body["migration"] = await session.scalar(
                    text("SELECT version_num FROM alembic_version")
                )
            body["database"] = "ok"
        except Exception as exc:
            body.update(status="degraded", database="unavailable", error=type(exc).__name__)
            return JSONResponse(body, status_code=503)
        hub: RealtimeHub = request.app.state.hub
        body["realtime"] = "listening" if hub.listening else "reconnecting"
        body["jobs"] = request.app.state.runner is not None
        body["ai"] = request.app.state.ai.claude.status
        return JSONResponse(body)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {"name": "Safha API", "docs": "/api/docs", "health": "/api/health"}

    return app


app = create_app()
