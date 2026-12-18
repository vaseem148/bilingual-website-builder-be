import uuid
from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.orm import created_at, uuid_pk


class Lead(Base):
    """A contact-form submission from a published site."""

    __tablename__ = "leads"
    __table_args__ = (Index("ix_leads_site_created", "site_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    site_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    page_slug: Mapped[str] = mapped_column(String(60))
    locale: Mapped[str] = mapped_column(String(2))
    name: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="new", server_default="new")
    created_at: Mapped[datetime] = created_at()


class PageView(Base):
    """Cookie-less counter: one row per site, page, locale and UTC day, incremented by upsert.

    No IP, no user agent, no identifier is stored, so there is nothing to consent to.
    """

    __tablename__ = "page_views"

    site_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True
    )
    page_slug: Mapped[str] = mapped_column(String(60), primary_key=True)
    locale: Mapped[str] = mapped_column(String(2), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
