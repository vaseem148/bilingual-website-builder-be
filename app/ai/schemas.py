import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.ai.generate import Emirate, Tone
from app.blocks.localized import LocalizedText
from app.core.schemas import ApiModel


class TranslateItemIn(ApiModel):
    key: str = Field(min_length=1, max_length=200)
    text: str = Field(max_length=20_000)
    html: bool = False


class TranslateIn(ApiModel):
    direction: Literal["en-ar", "ar-en"] = "en-ar"
    items: list[TranslateItemIn] = Field(min_length=1, max_length=200)


class TranslateItemOut(ApiModel):
    key: str
    text: str
    status: Literal["machine", "reviewed", "missing"]


class TranslateOut(ApiModel):
    items: list[TranslateItemOut]
    source: Literal["ai", "fallback"] = Field(
        description="ai = Claude translated; fallback = only glossary hits, the rest left missing"
    )
    glossary_hits: int


class GenerateIn(ApiModel):
    business_name: str = Field(min_length=2, max_length=80)
    business_name_ar: str | None = Field(default=None, max_length=80)
    business_type: str = Field(min_length=2, max_length=60)
    emirate: Emirate = "Dubai"
    tone: Tone = "friendly"
    description: str = Field(min_length=10, max_length=1500)


class GenerationOut(ApiModel):
    id: uuid.UUID
    status: Literal["queued", "running", "done", "failed"]
    progress: int
    step: str
    source: Literal["ai", "template"] | None
    site_id: uuid.UUID | None
    error: str | None
    created_at: datetime


class AiStatus(ApiModel):
    enabled: bool
    model: str
    breaker: str
    reason: str | None


class TemplateOut(ApiModel):
    id: str
    name: LocalizedText
    description: LocalizedText
    preview_image: str
    page_count: int
    primary_color: str
    sample_name: str
