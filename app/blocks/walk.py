"""Generic traversal of a page document: every LocalizedText with its JSON path."""

from collections.abc import Iterator
from dataclasses import dataclass

from pydantic import BaseModel

from app.blocks.localized import LocalizedText
from app.blocks.schema import PageDocument, Section


@dataclass(frozen=True)
class TextRef:
    section_id: str | None
    block_id: str | None
    path: str  # camelCase path inside the block (or page), e.g. "items.2.title"
    text: LocalizedText


def _alias(model: BaseModel, name: str) -> str:
    field = type(model).model_fields[name]
    return field.alias or name


def iter_model_texts(model: BaseModel, prefix: str = "") -> Iterator[tuple[str, LocalizedText]]:
    for name in type(model).model_fields:
        value = getattr(model, name)
        path = f"{prefix}{_alias(model, name)}"
        yield from _iter_value(value, path)


def _iter_value(value: object, path: str) -> Iterator[tuple[str, LocalizedText]]:
    if isinstance(value, LocalizedText):
        yield path, value
    elif isinstance(value, BaseModel):
        yield from iter_model_texts(value, f"{path}.")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _iter_value(item, f"{path}.{index}")


def iter_section_texts(section: Section) -> Iterator[TextRef]:
    for block in section.blocks:
        for path, text in iter_model_texts(block):
            yield TextRef(section.id, block.id, path, text)


def iter_document_texts(doc: PageDocument) -> Iterator[TextRef]:
    yield TextRef(None, None, "title", doc.title)
    for path, text in iter_model_texts(doc.seo, "seo."):
        yield TextRef(None, None, path, text)
    for section in doc.sections:
        yield from iter_section_texts(section)
