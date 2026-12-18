"""Unauthenticated endpoints used by published sites: the live snapshot, SEO files, forms, views.

The snapshot is immutable per version, so the response carries a strong ETag (the content hash)
and can be cached by the CDN / Next.js; a conditional request returns 304 without a body.
"""

from datetime import UTC, datetime
from typing import Any
from xml.sax.saxutils import escape

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select

from app.core.errors import NotFound
from app.core.ratelimit import client_ip
from app.core.schemas import ERROR_RESPONSES, ApiModel, OkResponse
from app.modules.auth.deps import DbDep, LimiterDep, SettingsDep
from app.modules.insights import service as insights
from app.modules.insights.schemas import LeadIn, ViewIn
from app.modules.publishing.models import SiteVersion
from app.modules.sites.models import Site

router = APIRouter(prefix="/public", tags=["public"], responses=ERROR_RESPONSES)


class PublicSite(ApiModel):
    site_id: str
    slug: str
    version_id: str
    version_number: int
    published_at: datetime | None
    content_hash: str
    site: dict[str, Any]
    pages: list[dict[str, Any]]


async def _live(db: DbDep, slug: str) -> tuple[Site, SiteVersion]:
    async with db.session() as session:
        row = (
            await session.execute(
                select(Site, SiteVersion)
                .join(SiteVersion, SiteVersion.id == Site.live_version_id)
                .where(Site.slug == slug)
            )
        ).one_or_none()
    if row is None:
        raise NotFound("Site")
    site, version = row
    return site, version


@router.get("/sites/{slug}", response_model=PublicSite)
async def live_snapshot(slug: str, request: Request, db: DbDep) -> Response:
    site, version = await _live(db, slug)
    etag = f'"{version.content_hash}"'
    headers = {
        "ETag": etag,
        "Cache-Control": "public, max-age=30, stale-while-revalidate=300",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    body = PublicSite(
        site_id=str(site.id),
        slug=site.slug,
        version_id=str(version.id),
        version_number=version.number,
        published_at=site.published_at,
        content_hash=version.content_hash,
        site=version.snapshot["site"],
        pages=version.snapshot["pages"],
    )
    return JSONResponse(body.model_dump(mode="json", by_alias=True), headers=headers)


def _alternates(base: str, slug: str, page_slug: str) -> dict[str, str]:
    suffix = "" if page_slug == "home" else f"/{page_slug}"
    return {loc: f"{base}/s/{slug}/{loc}{suffix}" for loc in ("en", "ar")}


@router.get("/sites/{slug}/sitemap.xml", response_class=Response)
async def sitemap(slug: str, db: DbDep, settings: SettingsDep) -> Response:
    """Every page in both languages, with hreflang alternates (absolute URLs, as crawlers need)."""
    site, version = await _live(db, slug)
    base = settings.public_web_url
    lastmod = (site.published_at or datetime.now(UTC)).date().isoformat()
    urls = []
    for page in version.snapshot["pages"]:
        alternates = _alternates(base, site.slug, page["slug"])
        links = "".join(
            f'<xhtml:link rel="alternate" hreflang="{loc}" href="{escape(href)}"/>'
            for loc, href in alternates.items()
        ) + (
            f'<xhtml:link rel="alternate" hreflang="x-default" '
            f'href="{escape(alternates[site.default_locale or "en"])}"/>'
        )
        urls += [
            f"<url><loc>{escape(href)}</loc><lastmod>{lastmod}</lastmod>{links}</url>"
            for href in alternates.values()
        ]
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">' + "".join(urls) + "</urlset>"
    )
    return Response(
        xml, media_type="application/xml", headers={"Cache-Control": "public, max-age=300"}
    )


@router.get("/sites/{slug}/robots.txt", response_class=PlainTextResponse)
async def robots(slug: str, db: DbDep, settings: SettingsDep) -> PlainTextResponse:
    site, _ = await _live(db, slug)
    base = settings.public_web_url
    text = f"User-agent: *\nAllow: /s/{site.slug}/\n\nSitemap: {base}/s/{site.slug}/sitemap.xml\n"
    return PlainTextResponse(text, headers={"Cache-Control": "public, max-age=3600"})


@router.post("/sites/{slug}/leads", response_model=OkResponse, status_code=201)
async def submit_lead(
    slug: str, data: LeadIn, request: Request, db: DbDep, limiter: LimiterDep
) -> OkResponse:
    """Contact-form submission from a published site (honeypot + per-IP and per-site limits)."""
    limiter.hit(f"lead:{client_ip(request)}", capacity=5, per_seconds=600)
    limiter.hit(f"lead-site:{slug}", capacity=60, per_seconds=3600)
    await insights.submit_lead(db, slug, data)
    return OkResponse()


@router.post("/sites/{slug}/views", status_code=204, response_class=Response)
async def view(
    slug: str, data: ViewIn, request: Request, db: DbDep, limiter: LimiterDep
) -> Response:
    """Cookie-less page view: increments a per-day counter; nothing about the visitor is stored."""
    limiter.hit(f"view:{client_ip(request)}", capacity=120, per_seconds=60)
    await insights.record_view(db, slug, data.page_slug, data.locale)
    return Response(status_code=204)
