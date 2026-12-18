import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import EmailStr, Field

from app.core.schemas import ApiModel

LeadStatus = Literal["new", "read", "archived"]


class LeadOut(ApiModel):
    id: uuid.UUID
    page_slug: str
    locale: str
    name: str
    email: str | None
    phone: str | None
    message: str
    status: LeadStatus
    created_at: datetime


class LeadStatusIn(ApiModel):
    status: LeadStatus


class LeadIn(ApiModel):
    page_slug: str = Field(default="home", max_length=60)
    locale: Literal["en", "ar"] = "en"
    name: str = Field(default="", max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40, pattern=r"^[0-9+()\-\s]{6,40}$")
    message: str = Field(default="", max_length=4000)
    # Honeypot: hidden from people by the published site; bots fill every field.
    website: str = Field(default="", max_length=200)


class ViewIn(ApiModel):
    page_slug: str = Field(default="home", max_length=60)
    locale: Literal["en", "ar"] = "en"


class DayPoint(ApiModel):
    day: date
    en: int
    ar: int
    total: int


class PageViews(ApiModel):
    slug: str
    views: int


class AnalyticsOut(ApiModel):
    days: list[DayPoint]
    total_views: int
    by_locale: dict[str, int]
    top_pages: list[PageViews]
    leads: int
