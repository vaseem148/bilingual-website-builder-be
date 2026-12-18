"""Sites, pages and conflict-safe autosave.

Autosave is optimistic concurrency on `pages.revision`:

    UPDATE pages SET document = :doc, revision = revision + 1
    WHERE id = :id AND revision = :base_revision
    RETURNING revision

Exactly one of N concurrent saves from the same base revision matches; Postgres re-checks the
WHERE clause after waiting on the row lock, so the others update nothing and get 409
REVISION_CONFLICT with the current revision. No lock is held between requests.
"""

import re
import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.blocks.localized import LocalizedText
from app.blocks.migrations import dump_document, load_document
from app.blocks.schema import Glossary, PageDocument, SiteSeo, Theme, empty_document
from app.core import metrics, realtime
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import AppError, Conflict, NotFound
from app.modules.auth.deps import CurrentUser
from app.modules.auth.models import User
from app.modules.insights.models import Lead, PageView
from app.modules.publishing.models import SiteVersion
from app.modules.publishing.snapshot import site_content_hash
from app.modules.sites.models import Page, PageRevision, Site
from app.modules.sites.schemas import (
    DraftSaved,
    LiveVersion,
    PageCreate,
    PageOut,
    PageSummary,
    RevisionDetail,
    RevisionOut,
    SiteCreate,
    SiteOut,
    SiteStatus,
    SiteSummary,
    SiteUpdate,
    UserBrief,
)
from app.modules.workspaces.access import require_page, require_site, require_workspace
from app.modules.workspaces.models import Role
from app.templates.library import Brand, BuiltSite, blank_site, build_site

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    slug = _SLUG_STRIP.sub("-", text.lower()).strip("-")[:50].strip("-")
    return slug or f"site-{secrets.token_hex(3)}"


def public_path(slug: str) -> str:
    return f"/s/{slug}"


async def _unique_slug(session: AsyncSession, wanted: str) -> str:
    slug = wanted
    for _ in range(20):
        taken = await session.scalar(
            select(func.count()).select_from(Site).where(Site.slug == slug)
        )
        if not taken:
            return slug
        slug = f"{wanted[:52]}-{secrets.token_hex(2)}"
    raise Conflict("SLUG_TAKEN", "Couldn't find a free address for this site")


def _brief(user: User | None) -> UserBrief | None:
    return UserBrief(id=user.id, name=user.name, color=user.color) if user else None


def touch(site: Site) -> None:
    site.content_updated_at = datetime.now(UTC)


# --- sites ---------------------------------------------------------------------------------------


async def create_site_from(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    name: str,
    slug: str,
    built: BuiltSite,
    business_type: str | None,
) -> Site:
    """Insert a site and its pages from already-validated content (templates, AI, seed)."""
    site = Site(
        workspace_id=workspace_id,
        name=name,
        slug=await _unique_slug(session, slug),
        business_type=business_type,
        theme=built.theme.model_dump(mode="json", by_alias=True),
        seo=built.seo.model_dump(mode="json", by_alias=True),
        glossary=built.glossary.model_dump(mode="json", by_alias=True),
        created_by=user_id,
    )
    session.add(site)
    await session.flush()
    for position, page in enumerate(built.pages):
        row = Page(
            site_id=site.id,
            slug=page.slug,
            position=position,
            document=dump_document(page.document),
            updated_by=user_id,
        )
        session.add(row)
        await session.flush()
        session.add(
            PageRevision(page_id=row.id, revision=1, document=row.document, saved_by=user_id)
        )
    return site


async def create_site(
    db: Database, workspace_id: uuid.UUID, user: CurrentUser, data: SiteCreate
) -> SiteOut:
    if data.template_id:
        built = build_site(data.template_id, Brand(name_en=data.name, name_ar=data.name_ar))
        business_type: str | None = built.business_type
    else:
        built = blank_site(Brand(name_en=data.name, name_ar=data.name_ar))
        business_type = None
    async with db.session() as session, session.begin():
        await require_workspace(session, workspace_id, user.id, Role.EDITOR)
        site = await create_site_from(
            session,
            workspace_id=workspace_id,
            user_id=user.id,
            name=data.name,
            slug=data.slug or slugify(data.name),
            built=built,
            business_type=business_type,
        )
        site_id = site.id
    return await get_site(db, site_id, user.id)


async def _status(session: AsyncSession, site: Site) -> SiteStatus:
    if site.live_version_id is None:
        return "draft"
    live_hash = await session.scalar(
        select(SiteVersion.content_hash).where(SiteVersion.id == site.live_version_id)
    )
    return "published" if live_hash == await site_content_hash(session, site) else "changes"


async def list_sites(
    db: Database, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> list[SiteSummary]:
    since = datetime.now(UTC).date() - timedelta(days=30)
    async with db.session() as session:
        await require_workspace(session, workspace_id, user_id)
        sites = (
            await session.scalars(
                select(Site)
                .where(Site.workspace_id == workspace_id)
                .order_by(Site.content_updated_at.desc())
            )
        ).all()
        out: list[SiteSummary] = []
        for site in sites:
            pages = (
                await session.scalars(
                    select(Page).where(Page.site_id == site.id).order_by(Page.position)
                )
            ).all()
            number = (
                await session.scalar(
                    select(SiteVersion.number).where(SiteVersion.id == site.live_version_id)
                )
                if site.live_version_id
                else None
            )
            new_leads = await session.scalar(
                select(func.count())
                .select_from(Lead)
                .where(Lead.site_id == site.id, Lead.status == "new")
            )
            views = await session.scalar(
                select(func.coalesce(func.sum(PageView.views), 0)).where(
                    PageView.site_id == site.id, PageView.day >= since
                )
            )
            out.append(
                SiteSummary(
                    id=site.id,
                    workspace_id=site.workspace_id,
                    name=site.name,
                    slug=site.slug,
                    business_type=site.business_type,
                    status=await _status(session, site),
                    live_version_number=number,
                    published_at=site.published_at,
                    updated_at=site.content_updated_at,
                    page_count=len(pages),
                    thumbnail=_thumbnail(pages),
                    primary_color=str(site.theme.get("primary", "#0f766e")),
                    new_leads=new_leads or 0,
                    recent_views=int(views or 0),
                    public_path=public_path(site.slug),
                )
            )
    return out


def _thumbnail(pages: Sequence[Page]) -> str | None:
    for page in pages:
        for section in page.document.get("sections", []):
            for block in section.get("blocks", []):
                image = block.get("image")
                if isinstance(image, dict) and image.get("src"):
                    return str(image["src"])
    return None


async def get_site(db: Database, site_id: uuid.UUID, user_id: uuid.UUID) -> SiteOut:
    async with db.session() as session:
        site, role = await require_site(session, site_id, user_id)
        pages = (
            await session.scalars(
                select(Page).where(Page.site_id == site.id).order_by(Page.position)
            )
        ).all()
        live = (
            await session.get(SiteVersion, site.live_version_id) if site.live_version_id else None
        )
        status = await _status(session, site)
    return SiteOut(
        id=site.id,
        workspace_id=site.workspace_id,
        name=site.name,
        slug=site.slug,
        business_type=site.business_type,
        default_locale="ar" if site.default_locale == "ar" else "en",
        theme=Theme.model_validate(site.theme),
        seo=SiteSeo.model_validate(site.seo),
        glossary=Glossary.model_validate(site.glossary or {}),
        role=role.value,
        status=status,
        pages=[
            PageSummary(
                id=p.id,
                slug=p.slug,
                position=p.position,
                title=LocalizedText.model_validate(p.document.get("title") or {}),
                revision=p.revision,
                updated_at=p.updated_at,
            )
            for p in pages
        ],
        live_version=LiveVersion(id=live.id, number=live.number, published_at=site.published_at)
        if live
        else None,
        scheduled_publish_at=site.scheduled_publish_at,
        last_publish_error=site.last_publish_error,
        public_path=public_path(site.slug),
    )


async def update_site(
    db: Database, site_id: uuid.UUID, user: CurrentUser, data: SiteUpdate
) -> SiteOut:
    fields = data.model_fields_set
    needs_owner = bool(fields & {"name", "slug", "default_locale"})
    async with db.session() as session, session.begin():
        site, _ = await require_site(
            session, site_id, user.id, Role.OWNER if needs_owner else Role.EDITOR, lock=True
        )
        if data.name is not None:
            site.name = data.name
        if data.slug is not None and data.slug != site.slug:
            taken = await session.scalar(
                select(func.count()).select_from(Site).where(Site.slug == data.slug)
            )
            if taken:
                raise Conflict("SLUG_TAKEN", "Another site already uses this address")
            site.slug = data.slug
        if data.default_locale is not None:
            site.default_locale = data.default_locale
        if data.theme is not None:
            site.theme = data.theme.model_dump(mode="json", by_alias=True)
        if data.seo is not None:
            site.seo = data.seo.model_dump(mode="json", by_alias=True)
        if data.glossary is not None:
            site.glossary = data.glossary.model_dump(mode="json", by_alias=True)
        touch(site)
        await realtime.publish(
            session,
            realtime.site_message(
                site.id, {"type": "site.updated", "by": {"id": str(user.id), "name": user.name}}
            ),
        )
    return await get_site(db, site_id, user.id)


async def delete_site(db: Database, site_id: uuid.UUID, user_id: uuid.UUID) -> None:
    async with db.session() as session, session.begin():
        site, _ = await require_site(session, site_id, user_id, Role.OWNER, lock=True)
        site.live_version_id = None
        await session.flush()
        await session.delete(site)


# --- pages ---------------------------------------------------------------------------------------


async def _page_out(session: AsyncSession, page: Page) -> PageOut:
    user = await session.get(User, page.updated_by) if page.updated_by else None
    return PageOut(
        id=page.id,
        site_id=page.site_id,
        slug=page.slug,
        position=page.position,
        revision=page.revision,
        document=load_document(page.document),
        updated_at=page.updated_at,
        updated_by=_brief(user),
    )


async def get_page(db: Database, page_id: uuid.UUID, user_id: uuid.UUID) -> PageOut:
    async with db.session() as session:
        page, _, _ = await require_page(session, page_id, user_id)
        return await _page_out(session, page)


async def create_page(
    db: Database, site_id: uuid.UUID, user: CurrentUser, data: PageCreate, settings: Settings
) -> PageOut:
    async with db.session() as session, session.begin():
        site, _ = await require_site(session, site_id, user.id, Role.EDITOR, lock=True)
        count = await session.scalar(
            select(func.count()).select_from(Page).where(Page.site_id == site.id)
        )
        if (count or 0) >= settings.max_pages_per_site:
            raise AppError(
                "TOO_MANY_PAGES",
                f"A site can have at most {settings.max_pages_per_site} pages",
                422,
            )
        if data.copy_from:
            source, source_site, _ = await require_page(session, data.copy_from, user.id)
            if source_site.id != site.id:
                raise NotFound("Page")
            doc = load_document(source.document)
            doc.title = data.title
        else:
            doc = empty_document(data.title.en, data.title.ar)
        page = Page(
            site_id=site.id,
            slug=data.slug,
            position=count or 0,
            document=dump_document(doc),
            updated_by=user.id,
        )
        session.add(page)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise Conflict(
                "PAGE_SLUG_TAKEN", "This site already has a page with that address"
            ) from exc
        session.add(
            PageRevision(page_id=page.id, revision=1, document=page.document, saved_by=user.id)
        )
        touch(site)
        await realtime.publish(session, realtime.site_message(site.id, {"type": "pages.changed"}))
        return await _page_out(session, page)


async def update_page(
    db: Database, page_id: uuid.UUID, user: CurrentUser, slug: str | None
) -> PageOut:
    async with db.session() as session, session.begin():
        page, site, _ = await require_page(session, page_id, user.id, Role.EDITOR)
        if slug is not None and slug != page.slug:
            page.slug = slug
            try:
                await session.flush()
            except IntegrityError as exc:
                raise Conflict(
                    "PAGE_SLUG_TAKEN", "This site already has a page with that address"
                ) from exc
            touch(site)
            await realtime.publish(
                session, realtime.site_message(site.id, {"type": "pages.changed"})
            )
        return await _page_out(session, page)


async def reorder_pages(
    db: Database, site_id: uuid.UUID, user_id: uuid.UUID, page_ids: list[uuid.UUID]
) -> None:
    async with db.session() as session, session.begin():
        site, _ = await require_site(session, site_id, user_id, Role.EDITOR, lock=True)
        pages = {
            p.id: p for p in (await session.scalars(select(Page).where(Page.site_id == site.id)))
        }
        if set(page_ids) != set(pages) or len(page_ids) != len(pages):
            raise AppError("BAD_ORDER", "Send every page of the site exactly once", 422)
        for position, page_id in enumerate(page_ids):
            pages[page_id].position = position
        touch(site)
        await realtime.publish(session, realtime.site_message(site.id, {"type": "pages.changed"}))


async def delete_page(db: Database, page_id: uuid.UUID, user_id: uuid.UUID) -> None:
    async with db.session() as session, session.begin():
        page, site, _ = await require_page(session, page_id, user_id, Role.EDITOR)
        await require_site(session, site.id, user_id, Role.EDITOR, lock=True)
        count = await session.scalar(
            select(func.count()).select_from(Page).where(Page.site_id == site.id)
        )
        if (count or 0) <= 1:
            raise Conflict("LAST_PAGE", "A site needs at least one page")
        await session.delete(page)
        touch(site)
        await realtime.publish(session, realtime.site_message(site.id, {"type": "pages.changed"}))


# --- autosave -----------------------------------------------------------------------------------


async def save_draft(
    db: Database,
    page_id: uuid.UUID,
    user: CurrentUser,
    base_revision: int,
    document: PageDocument,
    settings: Settings,
    *,
    client_id: str | None = None,
) -> DraftSaved:
    stored = dump_document(document)
    async with db.session() as session, session.begin():
        _, site, _ = await require_page(session, page_id, user.id, Role.EDITOR)
        row = (
            await session.execute(
                update(Page)
                .where(Page.id == page_id, Page.revision == base_revision)
                .values(
                    document=stored,
                    revision=Page.revision + 1,
                    updated_at=func.now(),
                    updated_by=user.id,
                )
                .returning(Page.revision, Page.updated_at)
            )
        ).one_or_none()
        if row is None:
            await _raise_conflict(session, page_id)
        assert row is not None
        revision, saved_at = row
        session.add(
            PageRevision(page_id=page_id, revision=revision, document=stored, saved_by=user.id)
        )
        await session.execute(
            delete(PageRevision).where(
                PageRevision.page_id == page_id,
                PageRevision.revision <= revision - settings.draft_history_limit,
            )
        )
        await session.execute(
            update(Site).where(Site.id == site.id).values(content_updated_at=func.now())
        )
        await realtime.publish(
            session,
            realtime.site_message(
                site.id,
                {
                    "type": "page.saved",
                    "pageId": str(page_id),
                    "revision": revision,
                    "by": {"id": str(user.id), "name": user.name, "color": user.color},
                    "clientId": client_id,
                    "document": stored,
                },
            ),
        )
    metrics.DRAFT_SAVES.labels("saved").inc()
    return DraftSaved(revision=revision, saved_at=saved_at)


async def _raise_conflict(session: AsyncSession, page_id: uuid.UUID) -> None:
    metrics.DRAFT_SAVES.labels("conflict").inc()
    current = (
        await session.execute(
            select(Page.revision, Page.updated_at, User.name)
            .outerjoin(User, User.id == Page.updated_by)
            .where(Page.id == page_id)
        )
    ).one()
    raise Conflict(
        "REVISION_CONFLICT",
        "Someone saved this page after you started editing",
        {
            "currentRevision": current.revision,
            "updatedAt": current.updated_at.isoformat(),
            "updatedBy": current.name,
        },
    )


async def history(db: Database, page_id: uuid.UUID, user_id: uuid.UUID) -> list[RevisionOut]:
    async with db.session() as session:
        await require_page(session, page_id, user_id)
        rows = (
            await session.execute(
                select(PageRevision, User)
                .outerjoin(User, User.id == PageRevision.saved_by)
                .where(PageRevision.page_id == page_id)
                .order_by(PageRevision.revision.desc())
            )
        ).all()
    return [
        RevisionOut(revision=r.revision, saved_at=r.saved_at, saved_by=_brief(u)) for r, u in rows
    ]


async def revision_detail(
    db: Database, page_id: uuid.UUID, revision: int, user_id: uuid.UUID
) -> RevisionDetail:
    async with db.session() as session:
        await require_page(session, page_id, user_id)
        row = (
            await session.execute(
                select(PageRevision, User)
                .outerjoin(User, User.id == PageRevision.saved_by)
                .where(PageRevision.page_id == page_id, PageRevision.revision == revision)
            )
        ).one_or_none()
    if row is None:
        raise NotFound("Revision")
    rev, user = row
    return RevisionDetail(
        revision=rev.revision,
        saved_at=rev.saved_at,
        saved_by=_brief(user),
        document=load_document(rev.document),
    )


async def restore_revision(
    db: Database,
    page_id: uuid.UUID,
    revision: int,
    base_revision: int,
    user: CurrentUser,
    settings: Settings,
) -> DraftSaved:
    """Restoring is just a save of an old document, so it obeys the same conflict rules."""
    detail = await revision_detail(db, page_id, revision, user.id)
    return await save_draft(db, page_id, user, base_revision, detail.document, settings)
