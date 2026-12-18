"""Site generation as a background job, with progress pushed to the requester over WebSocket."""

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import update

from app.ai.generate import GenerationRequest
from app.ai.models import Generation
from app.ai.schemas import GenerateIn, GenerationOut
from app.ai.services import AiServices
from app.core import realtime
from app.core.db import Database
from app.core.errors import NotFound
from app.core.jobs import enqueue
from app.modules.auth.deps import CurrentUser
from app.modules.sites.service import create_site_from, slugify
from app.modules.workspaces.access import require_workspace
from app.modules.workspaces.models import Role

log = structlog.get_logger("generation")

JOB_KIND = "ai.generate_site"


def _out(row: Generation) -> GenerationOut:
    return GenerationOut.model_validate(row, from_attributes=True)


async def start(
    db: Database, workspace_id: uuid.UUID, user: CurrentUser, data: GenerateIn
) -> GenerationOut:
    async with db.session() as session, session.begin():
        await require_workspace(session, workspace_id, user.id, Role.EDITOR)
        row = Generation(
            workspace_id=workspace_id,
            user_id=user.id,
            request=data.model_dump(mode="json"),
            step="Queued",
        )
        session.add(row)
        await session.flush()
        await enqueue(session, JOB_KIND, {"generationId": str(row.id)}, max_attempts=2)
        return _out(row)


async def get(db: Database, generation_id: uuid.UUID, user_id: uuid.UUID) -> GenerationOut:
    async with db.session() as session:
        row = await session.get(Generation, generation_id)
        if row is None or row.user_id != user_id:
            raise NotFound("Generation")
        await require_workspace(session, row.workspace_id, user_id)
        return _out(row)


async def _progress(
    db: Database, row_id: uuid.UUID, user_id: uuid.UUID, progress: int, step: str, **extra: Any
) -> None:
    values: dict[str, Any] = {"progress": progress, "step": step, **extra}
    async with db.session() as session, session.begin():
        await session.execute(update(Generation).where(Generation.id == row_id).values(**values))
        await realtime.publish(
            session,
            realtime.user_message(
                user_id,
                {
                    "type": "generation.progress",
                    "generationId": str(row_id),
                    "progress": progress,
                    "step": step,
                    "status": extra.get("status", "running"),
                    "siteId": str(extra["site_id"]) if extra.get("site_id") else None,
                    "source": extra.get("source"),
                },
            ),
        )


async def run(db: Database, ai: AiServices, payload: dict[str, Any]) -> None:
    generation_id = uuid.UUID(payload["generationId"])
    async with db.session() as session:
        row = await session.get(Generation, generation_id)
    if row is None or row.status == "done":
        return
    user_id, workspace_id = row.user_id, row.workspace_id
    data = GenerateIn.model_validate(row.request)
    request = GenerationRequest(
        business_name=data.business_name,
        business_name_ar=data.business_name_ar,
        business_type=data.business_type,
        emirate=data.emirate,
        tone=data.tone,
        description=data.description,
    )
    try:
        await _progress(
            db, generation_id, user_id, 10, "Understanding your business", status="running"
        )
        if ai.claude.available:
            await _progress(db, generation_id, user_id, 30, "Writing English and Arabic copy")
        result = await ai.generator.generate(request)
        await _progress(
            db, generation_id, user_id, 75, "Choosing photos and checking accessibility"
        )
        async with db.session() as session, session.begin():
            site = await create_site_from(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                name=data.business_name,
                slug=slugify(data.business_name),
                built=result.site,
                business_type=result.template_id,
            )
            site_id = site.id
        await _progress(
            db,
            generation_id,
            user_id,
            100,
            "Your site is ready",
            status="done",
            source=result.source,
            site_id=site_id,
            finished_at=datetime.now(UTC),
        )
        log.info("site_generated", generation_id=str(generation_id), source=result.source)
    except Exception as exc:
        await _progress(
            db,
            generation_id,
            user_id,
            100,
            "Generation failed",
            status="failed",
            error=type(exc).__name__,
            finished_at=datetime.now(UTC),
        )
        raise
