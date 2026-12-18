import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.core.schemas import ApiModel
from app.modules.sites.schemas import UserBrief


class IssueOut(ApiModel):
    code: str
    severity: Literal["error", "warning"]
    message: str
    page_id: str | None = None
    page_slug: str | None = None
    section_id: str | None = None
    block_id: str | None = None
    field: str | None = None
    locale: str | None = None


class ChecklistOut(ApiModel):
    issues: list[IssueOut]
    error_count: int
    warning_count: int
    can_publish: bool
    has_changes: bool
    content_hash: str
    live_hash: str | None


class PublishIn(ApiModel):
    note: str | None = Field(default=None, max_length=200)


class VersionOut(ApiModel):
    id: uuid.UUID
    number: int
    content_hash: str
    note: str | None
    trigger: str
    created_at: datetime
    created_by: UserBrief | None
    is_live: bool
    page_count: int


class PublishOut(ApiModel):
    version: VersionOut
    created: bool = Field(description="False when the content was already published (no-op)")
    warnings: list[IssueOut]
    public_path: str


class VersionDetail(VersionOut):
    snapshot: dict[str, Any]


class ScheduleIn(ApiModel):
    at: datetime


class ScheduleOut(ApiModel):
    scheduled_publish_at: datetime | None
