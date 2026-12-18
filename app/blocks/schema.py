"""The typed block schema of a page document.

A page is a list of sections; a section holds blocks. Blocks are a Pydantic discriminated union on
`type`, so an unknown block type or a misspelled field is a validation error, not silent data.
The same JSON (camelCase) is stored in Postgres, sent to the editor and frozen into published
versions. `schemaVersion` + `app.blocks.migrations` keep older documents loadable.
"""

import re
import secrets
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, field_validator

from app.blocks.localized import DocModel, LocalizedRichText, LocalizedText

SCHEMA_VERSION = 2

BlockId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{4,40}$")]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=60)]
HexColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]

_SAFE_HREF = re.compile(r"^(?:$|/|#|https?://|mailto:|tel:)", re.IGNORECASE)
_SAFE_SRC = re.compile(r"^(?:https://|/api/media/)", re.IGNORECASE)


def new_id(prefix: str = "b") -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


def _check_href(value: str) -> str:
    value = value.strip()
    if not _SAFE_HREF.match(value):
        raise ValueError("Links must start with /, #, https://, http://, mailto: or tel:")
    return value


def _check_src(value: str) -> str:
    value = value.strip()
    if value and not _SAFE_SRC.match(value):
        raise ValueError("Images must be https:// URLs or uploads from the media library")
    return value


Href = Annotated[str, Field(max_length=500), AfterValidator(_check_href)]
ImageSrc = Annotated[str, Field(max_length=1000), AfterValidator(_check_src)]


class ImageRef(DocModel):
    src: ImageSrc = ""
    alt: LocalizedText = Field(default_factory=LocalizedText)
    media_id: str | None = None
    width: int | None = Field(default=None, ge=1, le=10_000)
    height: int | None = Field(default=None, ge=1, le=10_000)


# --- blocks ------------------------------------------------------------------------------------


class HeroBlock(DocModel):
    id: BlockId
    type: Literal["hero"] = "hero"
    eyebrow: LocalizedText = Field(default_factory=LocalizedText)
    heading: LocalizedText = Field(default_factory=LocalizedText)
    subheading: LocalizedText = Field(default_factory=LocalizedText)
    cta_label: LocalizedText = Field(default_factory=LocalizedText)
    cta_href: Href = ""
    image: ImageRef | None = None
    layout: Literal["split", "center", "overlay"] = "split"


class RichTextBlock(DocModel):
    id: BlockId
    type: Literal["rich_text"] = "rich_text"
    body: LocalizedRichText = Field(default_factory=LocalizedRichText)
    align: Literal["start", "center"] = "start"


class ImageBlock(DocModel):
    id: BlockId
    type: Literal["image"] = "image"
    image: ImageRef = Field(default_factory=ImageRef)
    caption: LocalizedText = Field(default_factory=LocalizedText)
    aspect: Literal["wide", "square", "portrait"] = "wide"


class GalleryBlock(DocModel):
    id: BlockId
    type: Literal["gallery"] = "gallery"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    images: list[ImageRef] = Field(default_factory=list, max_length=24)
    columns: Literal[2, 3, 4] = 3


class FeatureItem(DocModel):
    icon: str = Field(default="sparkles", max_length=40)
    title: LocalizedText = Field(default_factory=LocalizedText)
    body: LocalizedText = Field(default_factory=LocalizedText)


class FeaturesBlock(DocModel):
    id: BlockId
    type: Literal["features"] = "features"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    intro: LocalizedText = Field(default_factory=LocalizedText)
    items: list[FeatureItem] = Field(default_factory=list, max_length=12)
    columns: Literal[2, 3, 4] = 3


class PricingPlan(DocModel):
    name: LocalizedText = Field(default_factory=LocalizedText)
    price: float = Field(default=0, ge=0, le=1_000_000_000)
    period: LocalizedText = Field(default_factory=LocalizedText)
    features: list[LocalizedText] = Field(default_factory=list, max_length=12)
    highlighted: bool = False
    cta_label: LocalizedText = Field(default_factory=LocalizedText)
    cta_href: Href = ""


class PricingBlock(DocModel):
    id: BlockId
    type: Literal["pricing"] = "pricing"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    intro: LocalizedText = Field(default_factory=LocalizedText)
    currency: Literal["AED", "SAR", "QAR", "KWD", "BHD", "OMR", "USD"] = "AED"
    plans: list[PricingPlan] = Field(default_factory=list, max_length=6)


class Testimonial(DocModel):
    quote: LocalizedText = Field(default_factory=LocalizedText)
    author: str = Field(default="", max_length=80)
    role: LocalizedText = Field(default_factory=LocalizedText)
    rating: int = Field(default=5, ge=1, le=5)
    avatar: ImageRef | None = None


class TestimonialsBlock(DocModel):
    id: BlockId
    type: Literal["testimonials"] = "testimonials"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    items: list[Testimonial] = Field(default_factory=list, max_length=12)


class FaqItem(DocModel):
    question: LocalizedText = Field(default_factory=LocalizedText)
    answer: LocalizedText = Field(default_factory=LocalizedText)


class FaqBlock(DocModel):
    id: BlockId
    type: Literal["faq"] = "faq"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    items: list[FaqItem] = Field(default_factory=list, max_length=20)


FormField = Literal["name", "email", "phone", "message"]
DEFAULT_FORM_FIELDS: tuple[FormField, ...] = ("name", "email", "phone", "message")


class ContactFormBlock(DocModel):
    id: BlockId
    type: Literal["contact_form"] = "contact_form"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    intro: LocalizedText = Field(default_factory=LocalizedText)
    fields: list[FormField] = Field(default_factory=lambda: list(DEFAULT_FORM_FIELDS))
    submit_label: LocalizedText = Field(default_factory=LocalizedText)
    success_message: LocalizedText = Field(default_factory=LocalizedText)

    @field_validator("fields")
    @classmethod
    def _unique_fields(cls, value: list[FormField]) -> list[FormField]:
        out = list(dict.fromkeys(value))
        if "email" not in out and "phone" not in out:
            raise ValueError("A contact form needs an email or a phone field")
        return out


class MapBlock(DocModel):
    id: BlockId
    type: Literal["map"] = "map"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    address: LocalizedText = Field(default_factory=LocalizedText)
    lat: float = Field(default=25.2048, ge=-90, le=90)
    lng: float = Field(default=55.2708, ge=-180, le=180)
    zoom: int = Field(default=15, ge=1, le=20)


class CtaBlock(DocModel):
    id: BlockId
    type: Literal["cta"] = "cta"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    body: LocalizedText = Field(default_factory=LocalizedText)
    button_label: LocalizedText = Field(default_factory=LocalizedText)
    button_href: Href = ""


Weekday = Literal["sat", "sun", "mon", "tue", "wed", "thu", "fri"]
Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class OpeningDay(DocModel):
    day: Weekday
    open: Clock = "09:00"
    close: Clock = "22:00"
    closed: bool = False


class HoursBlock(DocModel):
    id: BlockId
    type: Literal["hours"] = "hours"
    heading: LocalizedText = Field(default_factory=LocalizedText)
    days: list[OpeningDay] = Field(default_factory=list, max_length=7)
    note: LocalizedText = Field(default_factory=LocalizedText)

    @field_validator("days")
    @classmethod
    def _one_row_per_day(cls, value: list[OpeningDay]) -> list[OpeningDay]:
        seen = [d.day for d in value]
        if len(seen) != len(set(seen)):
            raise ValueError("Each weekday can appear only once")
        return value


class FooterLink(DocModel):
    label: LocalizedText = Field(default_factory=LocalizedText)
    href: Href = ""


class SocialLink(DocModel):
    kind: Literal["instagram", "facebook", "x", "tiktok", "linkedin", "whatsapp", "youtube"]
    url: Href


class FooterBlock(DocModel):
    id: BlockId
    type: Literal["footer"] = "footer"
    text: LocalizedText = Field(default_factory=LocalizedText)
    links: list[FooterLink] = Field(default_factory=list, max_length=12)
    social: list[SocialLink] = Field(default_factory=list, max_length=8)


Block = Annotated[
    HeroBlock
    | RichTextBlock
    | ImageBlock
    | GalleryBlock
    | FeaturesBlock
    | PricingBlock
    | TestimonialsBlock
    | FaqBlock
    | ContactFormBlock
    | MapBlock
    | CtaBlock
    | HoursBlock
    | FooterBlock,
    Field(discriminator="type"),
]

BLOCK_TYPES: tuple[str, ...] = (
    "hero",
    "rich_text",
    "image",
    "gallery",
    "features",
    "pricing",
    "testimonials",
    "faq",
    "contact_form",
    "map",
    "cta",
    "hours",
    "footer",
)


# --- page and site -----------------------------------------------------------------------------


class Section(DocModel):
    id: BlockId
    anchor: Slug | None = None
    background: Literal["default", "muted", "primary", "dark"] = "default"
    padding: Literal["sm", "md", "lg"] = "md"
    blocks: list[Block] = Field(default_factory=list, max_length=12)


class PageSeo(DocModel):
    title: LocalizedText = Field(default_factory=LocalizedText)
    description: LocalizedText = Field(default_factory=LocalizedText)
    og_image: ImageSrc | None = None


class PageDocument(DocModel):
    schema_version: Literal[2] = 2
    title: LocalizedText = Field(default_factory=LocalizedText)
    seo: PageSeo = Field(default_factory=PageSeo)
    sections: list[Section] = Field(default_factory=list, max_length=40)

    @field_validator("sections")
    @classmethod
    def _unique_ids(cls, sections: list[Section]) -> list[Section]:
        ids = [s.id for s in sections] + [b.id for s in sections for b in s.blocks]
        if len(ids) != len(set(ids)):
            raise ValueError("Section and block ids must be unique within a page")
        return sections


FontPair = Literal["modern", "classic", "friendly", "geometric"]


class Theme(DocModel):
    primary: HexColor = "#0f766e"
    accent: HexColor = "#f59e0b"
    background: HexColor = "#ffffff"
    surface: HexColor = "#f5f5f4"
    text: HexColor = "#1c1917"
    font_pair: FontPair = "modern"
    radius: int = Field(default=12, ge=0, le=28)


class SiteSeo(DocModel):
    site_name: LocalizedText = Field(default_factory=LocalizedText)
    description: LocalizedText = Field(default_factory=LocalizedText)
    og_image: ImageSrc | None = None


class GlossaryEntry(DocModel):
    """`keep`: a brand or product name written the same in both languages.
    `term`: a fixed translation that must always be used."""

    en: str = Field(min_length=1, max_length=120)
    ar: str = Field(default="", max_length=120)
    kind: Literal["keep", "term"] = "term"


class Glossary(DocModel):
    entries: list[GlossaryEntry] = Field(default_factory=list, max_length=200)


def empty_document(title_en: str = "Home", title_ar: str = "الرئيسية") -> PageDocument:
    return PageDocument(title=LocalizedText(en=title_en, ar=title_ar))
