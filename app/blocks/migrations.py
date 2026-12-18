"""Upgrades for stored page documents written by older versions of the editor.

Version 1 (the first release) differed from today's schema in three ways:
* a page was a flat `blocks` list (no sections),
* rich text was `{"type": "text", "html": {...}}`,
* any text could be a plain string (English only).

`migrate_document` applies each step in order until the document reaches SCHEMA_VERSION. Steps are
pure functions on JSON, so they are easy to test and can run lazily whenever a document is read.
"""

import copy
from collections.abc import Callable
from typing import Any

from app.blocks.schema import SCHEMA_VERSION, PageDocument, new_id

JsonDict = dict[str, Any]

# Fields that hold LocalizedText in v1 blocks (plain strings were allowed there).
_V1_TEXT_FIELDS = (
    "eyebrow",
    "heading",
    "subheading",
    "ctaLabel",
    "caption",
    "intro",
    "body",
    "submitLabel",
    "successMessage",
    "address",
    "buttonLabel",
    "note",
    "text",
    "title",
    "question",
    "answer",
    "role",
    "quote",
    "label",
    "name",
    "period",
    "alt",
)


def _as_localized(value: Any) -> Any:
    if isinstance(value, str):
        return {"en": value, "ar": "", "arStatus": "missing"}
    return value


def _upgrade_texts(node: Any) -> Any:
    if isinstance(node, list):
        return [_upgrade_texts(item) for item in node]
    if not isinstance(node, dict):
        return node
    out: JsonDict = {}
    for key, value in node.items():
        if key in _V1_TEXT_FIELDS and isinstance(value, str):
            out[key] = _as_localized(value)
        else:
            out[key] = _upgrade_texts(value)
    return out


def _v1_to_v2(doc: JsonDict) -> JsonDict:
    blocks = doc.pop("blocks", [])
    sections = doc.get("sections") or []
    for raw in blocks:
        block = raw
        if isinstance(raw, dict) and raw.get("type") == "text":
            block = {k: v for k, v in raw.items() if k != "html"}
            block.update(type="rich_text", body=raw.get("html", ""))
        sections.append({"id": new_id("s"), "blocks": [block]})
    doc["sections"] = sections
    upgraded: JsonDict = _upgrade_texts(doc)
    upgraded["schemaVersion"] = 2
    return upgraded


MIGRATIONS: dict[int, Callable[[JsonDict], JsonDict]] = {1: _v1_to_v2}


def document_version(doc: JsonDict) -> int:
    version = doc.get("schemaVersion", 1)
    return version if isinstance(version, int) else 1


def migrate_document(raw: JsonDict) -> JsonDict:
    """Return a copy of `raw` upgraded to the current schema version (JSON in, JSON out)."""
    doc = copy.deepcopy(raw)
    version = document_version(doc)
    if version > SCHEMA_VERSION:
        raise ValueError(f"Document schema version {version} is newer than this server")
    while version < SCHEMA_VERSION:
        doc = MIGRATIONS[version](doc)
        version = document_version(doc)
    return doc


def load_document(raw: JsonDict) -> PageDocument:
    """Migrate, then validate (sanitising rich text and normalising text statuses)."""
    return PageDocument.model_validate(migrate_document(raw))


def dump_document(doc: PageDocument) -> JsonDict:
    return doc.model_dump(mode="json", by_alias=True)
