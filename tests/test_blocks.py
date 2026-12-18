"""The block schema, LocalizedText, the HTML sanitiser, schema migrations and the checklist.

Property-based tests (Hypothesis) cover the parts that take arbitrary user input.
"""

import re
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from app.blocks.checklist import (
    PageInput,
    SiteInput,
    check_headings,
    check_images,
    check_links,
    check_required,
    check_theme,
    check_translations,
    run_checklist,
)
from app.blocks.contrast import contrast_ratio
from app.blocks.localized import LocalizedRichText, LocalizedText
from app.blocks.migrations import dump_document, load_document, migrate_document
from app.blocks.sanitize import sanitize_html
from app.blocks.schema import PageDocument, Theme
from app.templates.library import TEMPLATES

# --- strategies ----------------------------------------------------------------------------------

words = st.text(alphabet=st.characters(blacklist_categories=("Cs", "Cc")), min_size=0, max_size=40)
arabic = st.sampled_from(["", "مرحبا", "مطعم الزعفران", "احجز الآن", "  ", "نص عربي طويل قليلا"])
status = st.sampled_from(["missing", "machine", "reviewed"])
block_ids = st.from_regex(r"[a-z]{2}_[0-9a-f]{8}", fullmatch=True)


@st.composite
def localized(draw: st.DrawFn) -> dict[str, Any]:
    return {
        "en": draw(words),
        "ar": draw(st.one_of(arabic, words)),
        "enStatus": draw(status),
        "arStatus": draw(status),
    }


html_bits = st.sampled_from(
    [
        "<p>",
        "</p>",
        "<b>bold</b>",
        "<script>alert(1)</script>",
        '<a href="javascript:alert(1)">x</a>',
        '<a href="https://example.com" onclick="steal()">link</a>',
        "<img src=x onerror=alert(1)>",
        "<h2>Title</h2>",
        "<h1>Big</h1>",
        "<iframe src='https://evil.example'></iframe>",
        "<div style='color:red'>styled</div>",
        "<!-- comment -->",
        "نص عربي",
        "&",
        "<",
        ">",
        '"',
        "<ul><li>one</li></ul>",
        "<svg onload=alert(1)>",
    ]
)
html = st.one_of(st.lists(html_bits, max_size=12).map("".join), words)


@st.composite
def blocks(draw: st.DrawFn) -> dict[str, Any]:
    kind = draw(st.sampled_from(["hero", "rich_text", "faq", "cta", "features", "hours"]))
    block: dict[str, Any] = {"id": draw(block_ids), "type": kind}
    if kind == "hero":
        block |= {"heading": draw(localized()), "ctaHref": draw(st.sampled_from(["", "/", "#a"]))}
    elif kind == "rich_text":
        block |= {"body": {"en": draw(html), "ar": draw(html)}}
    elif kind == "faq":
        block |= {
            "items": draw(
                st.lists(
                    st.fixed_dictionaries({"question": localized(), "answer": localized()}),
                    max_size=3,
                )
            )
        }
    elif kind == "cta":
        block |= {"heading": draw(localized()), "buttonHref": "https://example.com"}
    elif kind == "features":
        block |= {
            "items": draw(st.lists(st.fixed_dictionaries({"title": localized()}), max_size=3))
        }
    else:
        days = draw(st.lists(st.sampled_from(["sat", "sun", "mon", "fri"]), unique=True))
        block |= {"days": [{"day": d, "open": "09:00", "close": "17:30"} for d in days]}
    return block


@st.composite
def documents(draw: st.DrawFn) -> dict[str, Any]:
    all_blocks = draw(st.lists(blocks(), max_size=6, unique_by=lambda b: b["id"]))
    sections = [
        {"id": f"s_{index:08x}", "blocks": all_blocks[index : index + 2]}
        for index in range(0, len(all_blocks), 2)
    ]
    return {"schemaVersion": 2, "title": draw(localized()), "sections": sections}


# --- schema --------------------------------------------------------------------------------------


@settings(max_examples=150, suppress_health_check=[HealthCheck.too_slow])
@given(documents())
def test_documents_round_trip_through_json(raw: dict[str, Any]) -> None:
    """validate -> dump -> validate is stable: what the API stores is what it serves back."""
    first = dump_document(PageDocument.model_validate(raw))
    second = dump_document(PageDocument.model_validate(first))
    assert first == second


@given(localized())
def test_status_always_matches_content(raw: dict[str, Any]) -> None:
    text = LocalizedText.model_validate(raw)
    for locale in ("en", "ar"):
        empty = not text.get(locale).strip()
        assert (text.status(locale) == "missing") == empty


def test_unknown_block_types_and_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        PageDocument.model_validate(
            {"sections": [{"id": "s_00000001", "blocks": [{"id": "b_1234", "type": "marquee"}]}]}
        )
    with pytest.raises(ValidationError):
        PageDocument.model_validate(
            {
                "sections": [
                    {"id": "s_00000001", "blocks": [{"id": "b_1234", "type": "hero", "x": 1}]}
                ]
            }
        )


@pytest.mark.parametrize(
    "href", ["javascript:alert(1)", "data:text/html,x", "  vbscript:x", "ftp://x"]
)
def test_dangerous_links_are_rejected(href: str) -> None:
    with pytest.raises(ValidationError):
        PageDocument.model_validate(
            {
                "sections": [
                    {
                        "id": "s_00000001",
                        "blocks": [{"id": "b_1234", "type": "cta", "buttonHref": href}],
                    }
                ]
            }
        )


def test_duplicate_ids_are_rejected() -> None:
    hero = {"id": "b_1234", "type": "hero"}
    with pytest.raises(ValidationError):
        PageDocument.model_validate(
            {"sections": [{"id": "s_00000001", "blocks": [hero, {**hero, "type": "cta"}]}]}
        )


# --- sanitiser -----------------------------------------------------------------------------------

DANGEROUS = re.compile(r"<script|<iframe|<img|<svg|<h1|\son\w+\s*=|javascript:|style=", re.I)


@settings(max_examples=300)
@given(html)
def test_sanitiser_is_idempotent_and_strips_dangerous_markup(value: str) -> None:
    cleaned = sanitize_html(value)
    assert sanitize_html(cleaned) == cleaned
    assert not DANGEROUS.search(cleaned)


def test_sanitiser_keeps_the_allowed_subset() -> None:
    value = '<h2>Menu</h2><p><strong>Lamb</strong> <a href="https://example.com">book</a></p>'
    cleaned = sanitize_html(value)
    assert "<h2>Menu</h2>" in cleaned
    assert "<strong>Lamb</strong>" in cleaned
    assert 'href="https://example.com"' in cleaned
    assert 'rel="noopener noreferrer"' in cleaned


def test_rich_text_status_uses_visible_text() -> None:
    text = LocalizedRichText.model_validate({"en": "<p><b>Hi</b></p>", "ar": "<p> </p>"})
    assert text.en_status == "reviewed"
    assert text.ar_status == "missing"


# --- migrations ----------------------------------------------------------------------------------


@st.composite
def v1_documents(draw: st.DrawFn) -> dict[str, Any]:
    v1_blocks = []
    for index in range(draw(st.integers(min_value=0, max_value=4))):
        if draw(st.booleans()):
            v1_blocks.append({"id": f"b_{index:04d}", "type": "text", "html": draw(html)})
        else:
            v1_blocks.append({"id": f"b_{index:04d}", "type": "hero", "heading": draw(words)})
    return {"title": draw(words), "blocks": v1_blocks}


@settings(max_examples=100)
@given(v1_documents())
def test_v1_documents_migrate_to_the_current_schema(raw: dict[str, Any]) -> None:
    doc = load_document(raw)
    assert doc.schema_version == 2
    assert sum(len(s.blocks) for s in doc.sections) == len(raw["blocks"])
    for section, original in zip(doc.sections, raw["blocks"], strict=True):
        block = section.blocks[0]
        assert block.type == ("rich_text" if original["type"] == "text" else "hero")
    current = dump_document(doc)
    assert migrate_document(current) == current  # already current: identity


def test_documents_from_the_future_are_refused() -> None:
    with pytest.raises(ValueError, match="newer"):
        migrate_document({"schemaVersion": 99})


# --- contrast & checklist ------------------------------------------------------------------------


def test_contrast_ratio_matches_wcag_reference_values() -> None:
    assert contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast_ratio("#ffffff", "#ffffff") == pytest.approx(1.0)
    assert contrast_ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)
    assert contrast_ratio("#0f766e", "#ffffff") == contrast_ratio("#ffffff", "#0f766e")


def test_low_contrast_theme_blocks_publishing() -> None:
    issues = list(check_theme(Theme(text="#9ca3af", background="#ffffff")))
    assert any(i.code == "LOW_CONTRAST" and i.severity == "error" for i in issues)
    assert not list(check_theme(Theme()))


def _doc(*blocks: dict[str, Any], title: str = "Home") -> PageDocument:
    return PageDocument.model_validate(
        {
            "title": {"en": title, "ar": "الرئيسية"},
            "sections": [{"id": f"s_{i:08x}", "blocks": [b]} for i, b in enumerate(blocks)],
        }
    )


def test_missing_and_machine_translations() -> None:
    doc = _doc(
        {"id": "b_0001", "type": "hero", "heading": {"en": "Welcome", "ar": ""}},
        {
            "id": "b_0002",
            "type": "cta",
            "heading": {"en": "Book", "ar": "احجز", "arStatus": "machine"},
            "buttonLabel": {"en": "Go", "ar": "اذهب"},
            "buttonHref": "/",
        },
    )
    issues = list(check_translations(doc))
    missing = [i for i in issues if i.code == "MISSING_TRANSLATION"]
    machine = [i for i in issues if i.code == "MACHINE_TRANSLATION"]
    assert [(i.block_id, i.field, i.locale, i.severity) for i in missing] == [
        ("b_0001", "heading", "ar", "error")
    ]
    assert [(i.block_id, i.locale, i.severity) for i in machine] == [("b_0002", "ar", "warning")]


def test_images_need_alt_text_in_both_languages() -> None:
    doc = _doc(
        {
            "id": "b_0001",
            "type": "gallery",
            "images": [
                {"src": "https://images.unsplash.com/x", "alt": {"en": "Food", "ar": "طعام"}},
                {"src": "https://images.unsplash.com/y", "alt": {"en": "Room"}},
            ],
        }
    )
    issues = list(check_images(doc))
    assert [(i.code, i.field, i.locale) for i in issues] == [("MISSING_ALT", "images.1.alt", "ar")]


def test_heading_order() -> None:
    ok = _doc(
        {"id": "b_0001", "type": "hero", "heading": {"en": "A", "ar": "أ"}},
        {"id": "b_0002", "type": "rich_text", "body": {"en": "<h2>B</h2><h3>C</h3>", "ar": "x"}},
    )
    assert not list(check_headings(ok))
    skipped = _doc(
        {"id": "b_0001", "type": "hero", "heading": {"en": "A", "ar": "أ"}},
        {"id": "b_0002", "type": "rich_text", "body": {"en": "<h4>Deep</h4>", "ar": "x"}},
        {"id": "b_0003", "type": "hero", "heading": {"en": "Again", "ar": "مرة"}},
    )
    codes = [i.code for i in check_headings(skipped)]
    assert codes == ["HEADING_ORDER", "MULTIPLE_H1"]
    no_hero = _doc({"id": "b_0001", "type": "rich_text", "body": {"en": "<p>x</p>", "ar": "س"}})
    assert [i.code for i in check_headings(no_hero)] == ["NO_H1"]


def test_required_fields_and_empty_pages() -> None:
    assert [i.code for i in check_required(PageDocument())] == ["EMPTY_PAGE"]
    doc = _doc({"id": "b_0001", "type": "cta", "heading": {"en": "Hi", "ar": "مرحبا"}})
    fields = sorted(i.field or "" for i in check_required(doc))
    assert fields == ["buttonHref", "buttonLabel"]


def test_broken_internal_links() -> None:
    home = _doc(
        {
            "id": "b_0001",
            "type": "hero",
            "heading": {"en": "A", "ar": "أ"},
            "ctaLabel": {"en": "Menu", "ar": "القائمة"},
            "ctaHref": "/menu",
        },
        {
            "id": "b_0002",
            "type": "footer",
            "text": {"en": "x", "ar": "س"},
            "links": [
                {"label": {"en": "Home", "ar": "ر"}, "href": "/"},
                {"label": {"en": "Gone", "ar": "غ"}, "href": "/gone"},
                {"label": {"en": "Anchor", "ar": "م"}, "href": "#nowhere"},
                {"label": {"en": "Web", "ar": "و"}, "href": "https://example.com"},
            ],
        },
    )
    menu = _doc({"id": "b_0003", "type": "hero", "heading": {"en": "Menu", "ar": "قائمة"}})
    site = SiteInput(
        theme=Theme(),
        pages=[PageInput("p1", "home", home), PageInput("p2", "menu", menu)],
    )
    issues = list(check_links(site.pages[0], site))
    assert [(i.field, i.severity) for i in issues] == [
        ("links.1.href", "error"),
        ("links.2.href", "warning"),
    ]


@pytest.mark.parametrize("template_id", list(TEMPLATES))
def test_every_template_passes_the_checklist(template_id: str) -> None:
    info = TEMPLATES[template_id]
    built = info.build(info.sample)
    site = SiteInput(
        theme=built.theme,
        pages=[PageInput(p.slug, p.slug, p.document) for p in built.pages],
    )
    assert 2 <= len(built.pages) <= 4
    assert run_checklist(site) == []
