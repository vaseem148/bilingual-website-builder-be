import uuid

from fastapi import APIRouter

from app.core.schemas import ERROR_RESPONSES, OkResponse
from app.modules.auth.deps import AuthUser, DbDep
from app.modules.publishing import service
from app.modules.publishing.schemas import (
    ChecklistOut,
    PublishIn,
    PublishOut,
    ScheduleIn,
    ScheduleOut,
    VersionDetail,
    VersionOut,
)

router = APIRouter(tags=["publishing"], responses=ERROR_RESPONSES)


@router.get("/sites/{site_id}/checklist", response_model=ChecklistOut)
async def checklist(site_id: uuid.UUID, user: AuthUser, db: DbDep) -> ChecklistOut:
    """Run the pre-publish checklist on the current drafts (errors block publishing)."""
    return await service.checklist(db, site_id, user.id)


@router.post("/sites/{site_id}/publish", response_model=PublishOut)
async def publish(site_id: uuid.UUID, data: PublishIn, user: AuthUser, db: DbDep) -> PublishOut:
    """Snapshot every page into an immutable version and make it live (idempotent by content)."""
    return await service.publish(db, site_id, user.id, data.note)


@router.get("/sites/{site_id}/versions", response_model=list[VersionOut])
async def versions(site_id: uuid.UUID, user: AuthUser, db: DbDep) -> list[VersionOut]:
    return await service.list_versions(db, site_id, user.id)


@router.get("/sites/{site_id}/versions/{version_id}", response_model=VersionDetail)
async def version(
    site_id: uuid.UUID, version_id: uuid.UUID, user: AuthUser, db: DbDep
) -> VersionDetail:
    return await service.version_detail(db, site_id, version_id, user.id)


@router.post("/sites/{site_id}/versions/{version_id}/rollback", response_model=VersionOut)
async def rollback(
    site_id: uuid.UUID, version_id: uuid.UUID, user: AuthUser, db: DbDep
) -> VersionOut:
    """Make an older version live again (one UPDATE of `live_version_id`)."""
    return await service.rollback(db, site_id, version_id, user.id)


@router.put("/sites/{site_id}/schedule", response_model=ScheduleOut)
async def schedule(site_id: uuid.UUID, data: ScheduleIn, user: AuthUser, db: DbDep) -> ScheduleOut:
    at = await service.schedule(db, site_id, user.id, data.at)
    return ScheduleOut(scheduled_publish_at=at)


@router.delete("/sites/{site_id}/schedule", response_model=OkResponse)
async def cancel_schedule(site_id: uuid.UUID, user: AuthUser, db: DbDep) -> OkResponse:
    await service.cancel_schedule(db, site_id, user.id)
    return OkResponse()
