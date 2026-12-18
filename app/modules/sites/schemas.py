import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.blocks.localized import LocalizedText
from app.blocks.schema import Glossary, PageDocument, SiteSeo, Slug, Theme
from app.core.schemas import ApiModel


class UserBrief(ApiModel):
    id: uuid.UUID
    name: str
    color: str


class SiteCreate(ApiModel):
    name: str = Field(min_length=2, max_length=120)
    name_ar: str | None = Field(default=None, max_length=120)
    slug: Slug | None = None
    template_id: str | None = Field(
        default=None, description="Start from a template; blank if omitted"
    )


class SiteUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    slug: Slug | None = None
    default_locale: Literal["en", "ar"] | None = None
    theme: Theme | None = None
    seo: SiteSeo | None = None
    glossary: Glossary | None = None


SiteStatus = Literal["draft", "published", "changes"]


class SiteSummary(ApiModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    business_type: str | None
    status: SiteStatus
    live_version_number: int | None
    published_at: datetime | None
    updated_at: datetime
    page_count: int
    thumbnail: str | None
    primary_color: str
    new_leads: int
    recent_views: int = Field(description="Page views in the last 30 days")
    public_path: str


class PageSummary(ApiModel):
    id: uuid.UUID
    slug: str
    position: int
    title: LocalizedText
    revision: int
    updated_at: datetime


class LiveVersion(ApiModel):
    id: uuid.UUID
    number: int
    published_at: datetime | None


class SiteOut(ApiModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    business_type: str | None
    default_locale: Literal["en", "ar"]
    theme: Theme
    seo: SiteSeo
    glossary: Glossary
    role: str
    status: SiteStatus
    pages: list[PageSummary]
    live_version: LiveVersion | None
    scheduled_publish_at: datetime | None
    last_publish_error: str | None
    public_path: str


class PageCreate(ApiModel):
    slug: Slug
    title: LocalizedText
    copy_from: uuid.UUID | None = Field(default=None, description="Duplicate an existing page")


class PageUpdate(ApiModel):
    slug: Slug | None = None


class PageOrder(ApiModel):
    page_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class PageOut(ApiModel):
    id: uuid.UUID
    site_id: uuid.UUID
    slug: str
    position: int
    revision: int
    document: PageDocument
    updated_at: datetime
    updated_by: UserBrief | None


class DraftSave(ApiModel):
    base_revision: int = Field(ge=0, description="The revision this edit was based on (If-Match)")
    document: PageDocument
    client_id: str | None = Field(
        default=None,
        max_length=40,
        description="Echoed in the realtime event so the saver can skip it",
    )


class DraftSaved(ApiModel):
    revision: int
    saved_at: datetime


class RevisionOut(ApiModel):
    revision: int
    saved_at: datetime
    saved_by: UserBrief | None


class RevisionDetail(RevisionOut):
    document: PageDocument


class RestoreIn(ApiModel):
    base_revision: int = Field(ge=0)
