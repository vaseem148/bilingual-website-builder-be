"""Demo data: three accounts in one workspace, three published sites with history, leads and views.

Runs once, when the database has no users (an advisory lock keeps two booting instances from
seeding twice). Everything is fictional. Version history is created through the real publish code
path and then back-dated, so the demo exercises the same rules as production.
"""

import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.blocks.localized import LocalizedText
from app.blocks.migrations import dump_document, load_document
from app.blocks.schema import HeroBlock, PageDocument, PricingBlock
from app.core.config import Settings
from app.core.db import Database
from app.core.security import hash_password
from app.modules.auth.models import User
from app.modules.insights.models import Lead, PageView
from app.modules.media.models import MediaAsset
from app.modules.publishing.service import publish_locked
from app.modules.sites.models import Page, PageRevision, Site
from app.modules.sites.service import create_site_from
from app.modules.workspaces.models import Membership, Role, Workspace
from app.seed.data import LEADS, MEDIA
from app.templates.kit import unsplash
from app.templates.library import Brand, build_site

log = structlog.get_logger("seed")

DEMO_PASSWORD = "Demo@123"
SEED_LOCK_ID = 7_340_105


@dataclass(frozen=True)
class DemoSite:
    template: str
    brand: Brand
    slug: str
    versions: int
    unpublished_change: bool
    traffic: int


DEMO_SITES = (
    DemoSite(
        "restaurant",
        Brand(
            "Saffron Table",
            "مائدة الزعفران",
            "JLT",
            "أبراج بحيرات جميرا",
            lat=25.0693,
            lng=55.1413,
        ),
        "saffron-table",
        versions=3,
        unpublished_change=False,
        traffic=140,
    ),
    DemoSite(
        "dental",
        Brand(
            "Marina Smiles Dental",
            "مارينا سمايلز لطب الأسنان",
            "Dubai Marina",
            "دبي مارينا",
            lat=25.0805,
            lng=55.1403,
        ),
        "marina-smiles",
        versions=2,
        unpublished_change=True,
        traffic=90,
    ),
    DemoSite(
        "real_estate",
        Brand(
            "Palm Crest Realty",
            "بالم كرست العقارية",
            "Business Bay",
            "الخليج التجاري",
            lat=25.1857,
            lng=55.2726,
        ),
        "palm-crest-realty",
        versions=3,
        unpublished_change=False,
        traffic=110,
    ),
)

# Small, realistic edits between versions: (hero subheading EN, AR) per version index.
EDITS: dict[str, list[tuple[str, str]]] = {
    "restaurant": [
        (
            "Family recipes from the Gulf and the Levant, now open for Friday brunch.",
            "وصفات عائلية من الخليج والشام، والآن نقدّم فطور الجمعة المتأخر.",
        ),
        (
            "Gulf and Levantine family recipes, cooked over charcoal. Friday brunch from 1 pm.",
            "وصفات عائلية من الخليج والشام تُطهى على الفحم. فطور الجمعة المتأخر من الواحدة ظهرًا.",
        ),
    ],
    "dental": [
        (
            "Same-week appointments, clear prices and evening slots until 9 pm.",
            "مواعيد خلال الأسبوع نفسه، وأسعار واضحة، ومواعيد مسائية حتى التاسعة.",
        ),
        (
            "Now open on Fridays from 2 pm. Same-week appointments and clear prices.",
            "مفتوحون الآن أيام الجمعة من الثانية ظهرًا. مواعيد خلال الأسبوع وأسعار واضحة.",
        ),
    ],
    "real_estate": [
        (
            "Apartments, townhouses and villas across Dubai, with free valuations this month.",
            "شقق وتاون هاوس وفلل في أنحاء دبي، مع تقييم مجاني هذا الشهر.",
        ),
        (
            "Apartments, townhouses and villas across Dubai. Off-plan launches every week.",
            "شقق وتاون هاوس وفلل في أنحاء دبي. مشاريع جديدة على الخريطة كل أسبوع.",
        ),
    ],
}


async def seed_if_empty(db: Database, settings: Settings) -> bool:
    async with db.session() as session, session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": SEED_LOCK_ID})
        users = await session.scalar(select(func.count()).select_from(User))
        if users:
            return False
        await seed(session, settings)
    log.info("seeded_demo_data")
    return True


async def seed(session: AsyncSession, settings: Settings) -> None:
    rng = random.Random(2026)
    password = hash_password(DEMO_PASSWORD, settings)
    owner = User(
        email="owner@safha.demo",
        name="Aisha Al Mansoori",
        password_hash=password,
        color="#6366f1",
        is_demo=True,
    )
    editor = User(
        email="editor@safha.demo",
        name="Karim Haddad",
        password_hash=password,
        color="#0ea5e9",
        is_demo=True,
    )
    viewer = User(
        email="viewer@safha.demo",
        name="Priya Nair",
        password_hash=password,
        color="#10b981",
        is_demo=True,
    )
    workspace = Workspace(name="Gulf Digital Studio")
    session.add_all([owner, editor, viewer, workspace])
    await session.flush()
    session.add_all(
        [
            Membership(workspace_id=workspace.id, user_id=owner.id, role=Role.OWNER),
            Membership(workspace_id=workspace.id, user_id=editor.id, role=Role.EDITOR),
            Membership(workspace_id=workspace.id, user_id=viewer.id, role=Role.VIEWER),
        ]
    )
    for photo_id, filename, alt_en, alt_ar in MEDIA:
        session.add(
            MediaAsset(
                workspace_id=workspace.id,
                uploaded_by=owner.id,
                filename=filename,
                source_url=unsplash(photo_id, 1600),
                width=1600,
                height=1067,
                alt=LocalizedText(en=alt_en, ar=alt_ar).model_dump(mode="json", by_alias=True),
            )
        )
    now = datetime.now(UTC)
    for demo in DEMO_SITES:
        site = await create_site_from(
            session,
            workspace_id=workspace.id,
            user_id=owner.id,
            name=demo.brand.name_en,
            slug=demo.slug,
            built=build_site(demo.template, demo.brand),
            business_type=demo.template,
        )
        await _publish_history(session, site, demo, owner, editor, now)
        await _leads(session, site, demo, rng, now)
        await _views(session, site, demo, rng, now.date())


async def _publish_history(
    session: AsyncSession,
    site: Site,
    demo: DemoSite,
    owner: User,
    editor: User,
    now: datetime,
) -> None:
    ages = [26, 12, 3][: demo.versions]
    for index, days_ago in enumerate(ages):
        if index > 0:
            await _edit_home(session, site, demo, index - 1, editor if index % 2 else owner)
        author = owner if index % 2 == 0 else editor
        version, _, _ = await publish_locked(
            session, site, author.id, note=None if index == 0 else "Updated hero copy"
        )
        when = now - timedelta(days=days_ago, hours=index * 3 + 2)
        version.created_at = when
        site.published_at = when
    if demo.unpublished_change:
        await _edit_pricing(session, site, editor)
    await session.flush()
    # Back-date the draft history to match the versions.
    await session.execute(
        update(PageRevision)
        .where(PageRevision.page_id.in_(select(Page.id).where(Page.site_id == site.id)))
        .values(saved_at=func.now() - timedelta(days=ages[-1]))
    )


async def _home(session: AsyncSession, site: Site) -> tuple[Page, PageDocument]:
    page = (
        await session.execute(select(Page).where(Page.site_id == site.id, Page.slug == "home"))
    ).scalar_one()
    return page, load_document(page.document)


async def _save(session: AsyncSession, page: Page, doc: PageDocument, user: User) -> None:
    page.document = dump_document(doc)
    page.revision += 1
    page.updated_by = user.id
    session.add(
        PageRevision(
            page_id=page.id, revision=page.revision, document=page.document, saved_by=user.id
        )
    )
    await session.flush()


async def _edit_home(
    session: AsyncSession, site: Site, demo: DemoSite, edit: int, user: User
) -> None:
    page, doc = await _home(session, site)
    en, ar = EDITS[demo.template][edit]
    for section in doc.sections:
        for block in section.blocks:
            if isinstance(block, HeroBlock):
                block.subheading = LocalizedText(en=en, ar=ar)
                await _save(session, page, doc, user)
                return


async def _edit_pricing(session: AsyncSession, site: Site, user: User) -> None:
    """A draft change that isn't published yet, so the dashboard shows "unpublished changes"."""
    pages = (await session.scalars(select(Page).where(Page.site_id == site.id))).all()
    for page in pages:
        doc = load_document(page.document)
        for section in doc.sections:
            for block in section.blocks:
                if isinstance(block, PricingBlock) and block.plans:
                    block.plans[0].price = 179
                    await _save(session, page, doc, user)
                    return


async def _leads(
    session: AsyncSession, site: Site, demo: DemoSite, rng: random.Random, now: datetime
) -> None:
    for index, lead in enumerate(LEADS[demo.template]):
        created = now - timedelta(days=rng.randint(0, 27), hours=rng.randint(0, 23))
        session.add(
            Lead(
                site_id=site.id,
                page_slug=str(lead.get("page", "contact")),
                locale=str(lead["locale"]),
                name=str(lead["name"]),
                email=lead.get("email"),
                phone=lead.get("phone"),
                message=str(lead["message"]),
                status="new" if index < 3 else "read",
                created_at=created,
            )
        )


async def _views(
    session: AsyncSession, site: Site, demo: DemoSite, rng: random.Random, today: date
) -> None:
    pages = (await session.scalars(select(Page.slug).where(Page.site_id == site.id))).all()
    weights = {slug: (1.0 if slug == "home" else 0.35) for slug in pages}
    rows: list[dict[str, Any]] = []
    for offset in range(30):
        day = today - timedelta(days=29 - offset)
        # Weekends in the UAE are Saturday/Sunday; traffic dips a little and grows over the month.
        weekend = day.weekday() in (5, 6)
        base = demo.traffic * (0.75 if weekend else 1.0) * (0.8 + offset / 75)
        for slug, weight in weights.items():
            for locale, share in (("en", 0.58), ("ar", 0.42)):
                views = max(0, round(base * weight * share * rng.uniform(0.75, 1.25)))
                rows.append(
                    {
                        "site_id": site.id,
                        "page_slug": slug,
                        "locale": locale,
                        "day": day,
                        "views": views,
                    }
                )
    session.add_all([PageView(**row) for row in rows])


__all__ = ["DEMO_PASSWORD", "DEMO_SITES", "seed", "seed_if_empty"]
