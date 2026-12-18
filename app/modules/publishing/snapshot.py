"""The publish snapshot: what a visitor sees, as one JSON document with a content hash."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.blocks.checklist import Issue, PageInput, SiteInput, run_checklist
from app.blocks.hashing import content_hash
from app.blocks.migrations import dump_document, load_document
from app.blocks.schema import PageDocument, SiteSeo, Theme
from app.modules.sites.models import Page, Site


async def build_snapshot(session: AsyncSession, site: Site) -> dict[str, Any]:
    """Every page (migrated + re-validated), the theme and SEO. Deterministic for equal content."""
    pages = (
        await session.scalars(select(Page).where(Page.site_id == site.id).order_by(Page.position))
    ).all()
    return {
        "site": {
            "name": site.name,
            "slug": site.slug,
            "defaultLocale": site.default_locale,
            "theme": Theme.model_validate(site.theme).model_dump(mode="json", by_alias=True),
            "seo": SiteSeo.model_validate(site.seo).model_dump(mode="json", by_alias=True),
        },
        "pages": [
            {
                "id": str(page.id),
                "slug": page.slug,
                "position": index,
                "document": dump_document(load_document(page.document)),
            }
            for index, page in enumerate(pages)
        ],
    }


async def site_content_hash(session: AsyncSession, site: Site) -> str:
    return content_hash(await build_snapshot(session, site))


def snapshot_checklist(snapshot: dict[str, Any]) -> list[Issue]:
    site = SiteInput(
        theme=Theme.model_validate(snapshot["site"]["theme"]),
        pages=[
            PageInput(
                id=page["id"],
                slug=page["slug"],
                document=PageDocument.model_validate(page["document"]),
            )
            for page in snapshot["pages"]
        ],
    )
    return run_checklist(site)
