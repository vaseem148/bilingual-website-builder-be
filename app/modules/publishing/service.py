"""One-click publish, rollback and scheduled publishing.

* Publish takes a row lock on the site (`SELECT ... FOR UPDATE`), builds the snapshot, runs the
  checklist and hashes the content. If a version with that hash exists it is re-used (publishing
  unchanged content is a no-op); otherwise a new immutable `site_versions` row is inserted. N
  concurrent clicks therefore produce exactly one new version: the first creates it, the others
  wait on the lock and then find the hash already live.
* Rollback re-points `sites.live_version_id` to an older version in one transaction.
* Scheduled publish is a job with `run_at` in the shared Postgres queue.
"""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.blocks.checklist import Issue, has_blocking
from app.blocks.hashing import content_hash
from app.core import metrics, realtime
from app.core.db import Database
from app.core.errors import AppError, NotFound
from app.core.jobs import Job, JobStatus, enqueue
from app.modules.auth.models import User
from app.modules.publishing.models import SiteVersion
from app.modules.publishing.schemas import (
    ChecklistOut,
    IssueOut,
    PublishOut,
    VersionDetail,
    VersionOut,
)
from app.modules.publishing.snapshot import build_snapshot, snapshot_checklist
from app.modules.sites.models import Site
from app.modules.sites.schemas import UserBrief
from app.modules.sites.service import public_path
from app.modules.workspaces.access import require_site
from app.modules.workspaces.models import Role

log = structlog.get_logger("publishing")

SCHEDULE_JOB = "publish.scheduled"
MAX_SCHEDULE_AHEAD = timedelta(days=60)


def _issue_out(issue: Issue) -> IssueOut:
    return IssueOut.model_validate(issue.to_dict())


async def checklist(db: Database, site_id: uuid.UUID, user_id: uuid.UUID) -> ChecklistOut:
    async with db.session() as session:
        site, _ = await require_site(session, site_id, user_id)
        snapshot = await build_snapshot(session, site)
        live_hash = (
            await session.scalar(
                select(SiteVersion.content_hash).where(SiteVersion.id == site.live_version_id)
            )
            if site.live_version_id
            else None
        )
    issues = snapshot_checklist(snapshot)
    digest = content_hash(snapshot)
    errors = sum(1 for i in issues if i.severity == "error")
    return ChecklistOut(
        issues=[_issue_out(i) for i in issues],
        error_count=errors,
        warning_count=len(issues) - errors,
        can_publish=errors == 0,
        has_changes=digest != live_hash,
        content_hash=digest,
        live_hash=live_hash,
    )


async def _version_out(
    session: AsyncSession, version: SiteVersion, live_id: uuid.UUID | None
) -> VersionOut:
    user = await session.get(User, version.created_by) if version.created_by else None
    return VersionOut(
        id=version.id,
        number=version.number,
        content_hash=version.content_hash,
        note=version.note,
        trigger=version.trigger,
        created_at=version.created_at,
        created_by=UserBrief(id=user.id, name=user.name, color=user.color) if user else None,
        is_live=version.id == live_id,
        page_count=len(version.snapshot.get("pages", [])),
    )


async def publish_locked(
    session: AsyncSession,
    site: Site,
    user_id: uuid.UUID | None,
    *,
    note: str | None = None,
    trigger: str = "manual",
) -> tuple[SiteVersion, bool, list[Issue]]:
    """Publish inside the caller's transaction. The caller must hold the site's row lock."""
    snapshot = await build_snapshot(session, site)
    issues = snapshot_checklist(snapshot)
    if has_blocking(issues):
        metrics.PUBLISHES.labels("blocked").inc()
        raise AppError(
            "PUBLISH_BLOCKED",
            "Fix the blocking issues before publishing",
            422,
            {"issues": [i.to_dict() for i in issues if i.severity == "error"]},
        )
    digest = content_hash(snapshot)
    version = (
        await session.execute(
            select(SiteVersion).where(
                SiteVersion.site_id == site.id, SiteVersion.content_hash == digest
            )
        )
    ).scalar_one_or_none()
    created = version is None
    if version is None:
        number = (
            await session.scalar(
                select(func.coalesce(func.max(SiteVersion.number), 0)).where(
                    SiteVersion.site_id == site.id
                )
            )
            or 0
        ) + 1
        version = SiteVersion(
            site_id=site.id,
            number=number,
            content_hash=digest,
            snapshot=snapshot,
            note=note,
            trigger=trigger,
            created_by=user_id,
        )
        session.add(version)
        await session.flush()
    changed = site.live_version_id != version.id
    if changed:
        site.live_version_id = version.id
        site.published_at = datetime.now(UTC)
    site.last_publish_error = None
    if changed:
        await realtime.publish(
            session,
            realtime.site_message(
                site.id,
                {
                    "type": "site.published",
                    "versionId": str(version.id),
                    "number": version.number,
                    "slug": site.slug,
                },
            ),
        )
    metrics.PUBLISHES.labels("created" if created else ("repointed" if changed else "noop")).inc()
    return version, created, [i for i in issues if i.severity == "warning"]


async def publish(
    db: Database, site_id: uuid.UUID, user_id: uuid.UUID, note: str | None = None
) -> PublishOut:
    async with db.session() as session, session.begin():
        site, _ = await require_site(session, site_id, user_id, Role.EDITOR, lock=True)
        version, created, warnings = await publish_locked(session, site, user_id, note=note)
        out = await _version_out(session, version, site.live_version_id)
        path = public_path(site.slug)
    return PublishOut(
        version=out, created=created, warnings=[_issue_out(w) for w in warnings], public_path=path
    )


async def rollback(
    db: Database, site_id: uuid.UUID, version_id: uuid.UUID, user_id: uuid.UUID
) -> VersionOut:
    async with db.session() as session, session.begin():
        site, _ = await require_site(session, site_id, user_id, Role.EDITOR, lock=True)
        version = await session.get(SiteVersion, version_id)
        if version is None or version.site_id != site.id:
            raise NotFound("Version")
        if site.live_version_id != version.id:
            site.live_version_id = version.id
            site.published_at = datetime.now(UTC)
            metrics.ROLLBACKS.inc()
            await realtime.publish(
                session,
                realtime.site_message(
                    site.id,
                    {
                        "type": "site.published",
                        "versionId": str(version.id),
                        "number": version.number,
                        "slug": site.slug,
                        "rollback": True,
                    },
                ),
            )
        return await _version_out(session, version, site.live_version_id)


async def list_versions(db: Database, site_id: uuid.UUID, user_id: uuid.UUID) -> list[VersionOut]:
    async with db.session() as session:
        site, _ = await require_site(session, site_id, user_id)
        versions = (
            await session.scalars(
                select(SiteVersion)
                .where(SiteVersion.site_id == site.id)
                .order_by(SiteVersion.number.desc())
            )
        ).all()
        return [await _version_out(session, v, site.live_version_id) for v in versions]


async def version_detail(
    db: Database, site_id: uuid.UUID, version_id: uuid.UUID, user_id: uuid.UUID
) -> VersionDetail:
    async with db.session() as session:
        site, _ = await require_site(session, site_id, user_id)
        version = await session.get(SiteVersion, version_id)
        if version is None or version.site_id != site.id:
            raise NotFound("Version")
        out = await _version_out(session, version, site.live_version_id)
    return VersionDetail(**out.model_dump(), snapshot=version.snapshot)


# --- scheduling ---------------------------------------------------------------------------------


def _dedupe_key(site_id: uuid.UUID) -> str:
    return f"publish:{site_id}"


async def schedule(
    db: Database, site_id: uuid.UUID, user_id: uuid.UUID, at: datetime
) -> datetime | None:
    if at.tzinfo is None:
        raise AppError("TIMEZONE_REQUIRED", "Send the time with a timezone (ISO 8601)", 422)
    now = datetime.now(UTC)
    if at <= now + timedelta(seconds=30) or at > now + MAX_SCHEDULE_AHEAD:
        raise AppError("BAD_SCHEDULE", "Pick a time between a minute and 60 days from now", 422)
    async with db.session() as session, session.begin():
        site, _ = await require_site(session, site_id, user_id, Role.EDITOR, lock=True)
        await session.execute(
            delete(Job).where(
                Job.dedupe_key == _dedupe_key(site.id), Job.status == JobStatus.QUEUED
            )
        )
        await enqueue(
            session,
            SCHEDULE_JOB,
            {"siteId": str(site.id), "userId": str(user_id), "at": at.astimezone(UTC).isoformat()},
            dedupe_key=_dedupe_key(site.id),
            run_at=at,
            max_attempts=3,
        )
        site.scheduled_publish_at = at
        return site.scheduled_publish_at


async def cancel_schedule(db: Database, site_id: uuid.UUID, user_id: uuid.UUID) -> None:
    async with db.session() as session, session.begin():
        site, _ = await require_site(session, site_id, user_id, Role.EDITOR, lock=True)
        await session.execute(
            delete(Job).where(
                Job.dedupe_key == _dedupe_key(site.id), Job.status == JobStatus.QUEUED
            )
        )
        site.scheduled_publish_at = None


async def run_scheduled(db: Database, payload: dict[str, str]) -> None:
    """Job handler. Stale jobs (rescheduled or cancelled) are skipped; blocked publishes are
    recorded on the site instead of retried, since retrying can't fix content."""
    site_id = uuid.UUID(payload["siteId"])
    user_id = uuid.UUID(payload["userId"])
    async with db.session() as session, session.begin():
        try:
            site, _ = await require_site(session, site_id, user_id, Role.EDITOR, lock=True)
        except AppError:
            log.info("scheduled_publish_skipped", site_id=str(site_id), reason="no_access")
            return
        planned = site.scheduled_publish_at
        if planned is None or planned.astimezone(UTC).isoformat() != payload["at"]:
            log.info("scheduled_publish_skipped", site_id=str(site_id), reason="stale")
            return
        site.scheduled_publish_at = None
        try:
            async with session.begin_nested():
                await publish_locked(session, site, user_id, note="Scheduled", trigger="scheduled")
        except AppError as exc:
            site.last_publish_error = exc.message[:300]
            log.warning("scheduled_publish_blocked", site_id=str(site_id), code=exc.code)
