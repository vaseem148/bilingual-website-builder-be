"""Leads from contact forms and the cookie-less page-view counter."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core import metrics
from app.core.db import Database
from app.core.errors import AppError, NotFound
from app.modules.insights.models import Lead, PageView
from app.modules.insights.schemas import (
    AnalyticsOut,
    DayPoint,
    LeadIn,
    LeadOut,
    LeadStatus,
    PageViews,
)
from app.modules.sites.models import Site
from app.modules.workspaces.access import require_site, require_workspace
from app.modules.workspaces.models import Role


async def live_site_id(db: Database, slug: str) -> uuid.UUID:
    async with db.session() as session:
        site_id: uuid.UUID | None = await session.scalar(
            select(Site.id).where(Site.slug == slug, Site.live_version_id.is_not(None))
        )
    if site_id is None:
        raise NotFound("Site")
    return site_id


async def submit_lead(db: Database, slug: str, data: LeadIn) -> bool:
    """Returns False when the honeypot caught a bot (the response looks the same either way)."""
    if data.website.strip():
        metrics.LEADS.labels("honeypot").inc()
        return False
    if not data.email and not data.phone:
        raise AppError("CONTACT_REQUIRED", "Please leave an email address or a phone number", 422)
    site_id = await live_site_id(db, slug)
    async with db.session() as session, session.begin():
        session.add(
            Lead(
                site_id=site_id,
                page_slug=data.page_slug,
                locale=data.locale,
                name=data.name.strip(),
                email=str(data.email) if data.email else None,
                phone=data.phone,
                message=data.message.strip(),
            )
        )
    metrics.LEADS.labels("stored").inc()
    return True


async def record_view(db: Database, slug: str, page_slug: str, locale: str) -> None:
    site_id = await live_site_id(db, slug)
    today = datetime.now(UTC).date()
    stmt = insert(PageView).values(
        site_id=site_id, page_slug=page_slug[:60], locale=locale, day=today, views=1
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["site_id", "page_slug", "locale", "day"],
        set_={"views": PageView.views + 1},
    )
    async with db.session() as session, session.begin():
        await session.execute(stmt)


async def list_leads(
    db: Database, site_id: uuid.UUID, user_id: uuid.UUID, status: LeadStatus | None
) -> list[LeadOut]:
    async with db.session() as session:
        await require_site(session, site_id, user_id)
        stmt = select(Lead).where(Lead.site_id == site_id)
        if status:
            stmt = stmt.where(Lead.status == status)
        rows = (await session.scalars(stmt.order_by(Lead.created_at.desc()).limit(500))).all()
    return [LeadOut.model_validate(r) for r in rows]


async def set_lead_status(
    db: Database, lead_id: uuid.UUID, user_id: uuid.UUID, status: LeadStatus
) -> LeadOut:
    async with db.session() as session, session.begin():
        lead = await session.get(Lead, lead_id)
        if lead is None:
            raise NotFound("Lead")
        await require_site(session, lead.site_id, user_id, Role.EDITOR)
        lead.status = status
        return LeadOut.model_validate(lead)


async def analytics(
    db: Database, site_id: uuid.UUID, user_id: uuid.UUID, days: int
) -> AnalyticsOut:
    today = datetime.now(UTC).date()
    since = today - timedelta(days=days - 1)
    async with db.session() as session:
        site, _ = await require_site(session, site_id, user_id)
        await require_workspace(session, site.workspace_id, user_id)
        rows = (
            await session.execute(
                select(PageView.day, PageView.locale, func.sum(PageView.views))
                .where(PageView.site_id == site_id, PageView.day >= since)
                .group_by(PageView.day, PageView.locale)
            )
        ).all()
        pages = (
            await session.execute(
                select(PageView.page_slug, func.sum(PageView.views).label("v"))
                .where(PageView.site_id == site_id, PageView.day >= since)
                .group_by(PageView.page_slug)
                .order_by(func.sum(PageView.views).desc())
                .limit(10)
            )
        ).all()
        leads = await session.scalar(
            select(func.count())
            .select_from(Lead)
            .where(
                Lead.site_id == site_id,
                Lead.created_at >= datetime.combine(since, datetime.min.time(), tzinfo=UTC),
            )
        )
    per_day: dict[date, dict[str, int]] = {
        since + timedelta(days=i): {"en": 0, "ar": 0} for i in range(days)
    }
    for day, locale, views in rows:
        if day in per_day and locale in ("en", "ar"):
            per_day[day][locale] += int(views)
    points = [
        DayPoint(day=d, en=v["en"], ar=v["ar"], total=v["en"] + v["ar"])
        for d, v in sorted(per_day.items())
    ]
    by_locale = {
        "en": sum(p.en for p in points),
        "ar": sum(p.ar for p in points),
    }
    return AnalyticsOut(
        days=points,
        total_views=by_locale["en"] + by_locale["ar"],
        by_locale=by_locale,
        top_pages=[PageViews(slug=slug, views=int(v)) for slug, v in pages],
        leads=leads or 0,
    )
