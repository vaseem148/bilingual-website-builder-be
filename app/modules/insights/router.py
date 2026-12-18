import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.schemas import ERROR_RESPONSES
from app.modules.auth.deps import AuthUser, DbDep
from app.modules.insights import service
from app.modules.insights.schemas import AnalyticsOut, LeadOut, LeadStatus, LeadStatusIn

router = APIRouter(tags=["insights"], responses=ERROR_RESPONSES)


@router.get("/sites/{site_id}/leads", response_model=list[LeadOut])
async def leads(
    site_id: uuid.UUID, user: AuthUser, db: DbDep, status: LeadStatus | None = None
) -> list[LeadOut]:
    return await service.list_leads(db, site_id, user.id, status)


@router.patch("/leads/{lead_id}", response_model=LeadOut)
async def lead_status(lead_id: uuid.UUID, data: LeadStatusIn, user: AuthUser, db: DbDep) -> LeadOut:
    return await service.set_lead_status(db, lead_id, user.id, data.status)


@router.get("/sites/{site_id}/analytics", response_model=AnalyticsOut)
async def analytics(
    site_id: uuid.UUID,
    user: AuthUser,
    db: DbDep,
    days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> AnalyticsOut:
    """Daily page views per language (cookie-less counter) and leads in the period."""
    return await service.analytics(db, site_id, user.id, days)
