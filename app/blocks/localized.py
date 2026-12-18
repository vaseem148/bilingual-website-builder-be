"""LocalizedText: every user-visible string exists in English and Arabic, each with a status.

* `missing`  - the language is empty (computed, never trusted from the client)
* `machine`  - filled by machine translation or AI generation; needs a human look
* `reviewed` - written or approved by a person

The validator normalises the status from the content, so `{"en": "Hi", "ar": ""}` always ends up
with `arStatus: "missing"` and a stored document can never claim a translation it doesn't have.
"""

from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.blocks.sanitize import MAX_HTML_LENGTH, html_to_text, sanitize_html

TextStatus = Literal["missing", "machine", "reviewed"]
Locale = Literal["en", "ar"]
LOCALES: tuple[Locale, Locale] = ("en", "ar")

MAX_TEXT_LENGTH = 2_000


class DocModel(BaseModel):
    """Base for everything stored inside a page document: camelCase JSON, unknown keys rejected."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        validate_assignment=False,
        # Responses always include defaulted fields, so the OpenAPI output schema says so too.
        json_schema_serialization_defaults_required=True,
    )


def _normalise(text: str, status: TextStatus, *, rich: bool) -> TextStatus:
    visible = html_to_text(text) if rich else text.strip()
    if not visible:
        return "missing"
    return "reviewed" if status == "missing" else status


class LocalizedText(DocModel):
    en: str = Field(default="", max_length=MAX_TEXT_LENGTH)
    ar: str = Field(default="", max_length=MAX_TEXT_LENGTH)
    en_status: TextStatus = "reviewed"
    ar_status: TextStatus = "reviewed"

    RICH: ClassVar[bool] = False

    @model_validator(mode="after")
    def _derive_status(self) -> "LocalizedText":
        self.en_status = _normalise(self.en, self.en_status, rich=self.RICH)
        self.ar_status = _normalise(self.ar, self.ar_status, rich=self.RICH)
        return self

    def get(self, locale: Locale) -> str:
        return self.en if locale == "en" else self.ar

    def status(self, locale: Locale) -> TextStatus:
        return self.en_status if locale == "en" else self.ar_status

    def visible(self, locale: Locale) -> str:
        return self.get(locale).strip()

    @property
    def is_empty(self) -> bool:
        return not self.visible("en") and not self.visible("ar")


def _clean_html(value: str) -> str:
    return sanitize_html(value)


RichHtml = Annotated[str, Field(max_length=MAX_HTML_LENGTH), AfterValidator(_clean_html)]


class LocalizedRichText(LocalizedText):
    """Same contract, but the values are sanitised HTML fragments."""

    en: RichHtml = ""
    ar: RichHtml = ""

    RICH: ClassVar[bool] = True

    def visible(self, locale: Locale) -> str:
        return html_to_text(self.get(locale))


def lt(en: str = "", ar: str = "", *, ar_status: TextStatus = "reviewed") -> LocalizedText:
    """Shorthand used by templates and tests."""
    return LocalizedText(en=en, ar=ar, ar_status=ar_status)


def rich(en: str = "", ar: str = "") -> LocalizedRichText:
    return LocalizedRichText(en=en, ar=ar)
