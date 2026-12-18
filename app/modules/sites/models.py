import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.orm import created_at, tz_datetime, user_ref, uuid_pk


class Site(Base):
    """A website. Its pages hold editable drafts; `live_version_id` points at the published one."""

    __tablename__ = "sites"

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    business_type: Mapped[str | None] = mapped_column(String(40))
    default_locale: Mapped[str] = mapped_column(String(2), default="en", server_default="en")
    theme: Mapped[dict[str, Any]] = mapped_column(JSONB)
    seo: Mapped[dict[str, Any]] = mapped_column(JSONB)
    glossary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    # Bumped by every draft change (pages or settings): "has unpublished changes" is a comparison.
    content_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    live_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("site_versions.id", ondelete="SET NULL", use_alter=True, name="fk_sites_live")
    )
    published_at: Mapped[datetime | None] = tz_datetime()
    scheduled_publish_at: Mapped[datetime | None] = tz_datetime()
    last_publish_error: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at()


class Page(Base):
    """A page draft. `revision` increments on every save (optimistic concurrency)."""

    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("site_id", "slug"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(60))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at()


class PageRevision(Base):
    """Draft history: the last N autosaves of a page, for "restore an earlier draft"."""

    __tablename__ = "page_revisions"
    __table_args__ = (UniqueConstraint("page_id", "revision"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    page_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pages.id", ondelete="CASCADE"), index=True
    )
    revision: Mapped[int] = mapped_column(Integer)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    saved_by: Mapped[uuid.UUID | None] = user_ref()
    saved_at: Mapped[datetime] = created_at()
