"""Pre-publish checklist: pure functions from site content to a list of issues.

`error` issues block publishing; `warning` issues are shown but don't block. Every rule is a small
function so it can be unit-tested on its own, and the editor shows the same list before publishing.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Literal

from app.blocks.contrast import best_text_on, contrast_ratio
from app.blocks.localized import LOCALES, LocalizedText
from app.blocks.schema import (
    Block,
    ContactFormBlock,
    CtaBlock,
    FaqBlock,
    FeaturesBlock,
    FooterBlock,
    GalleryBlock,
    HeroBlock,
    HoursBlock,
    ImageBlock,
    ImageRef,
    PageDocument,
    PricingBlock,
    RichTextBlock,
    TestimonialsBlock,
    Theme,
)
from app.blocks.walk import iter_document_texts, iter_model_texts

Severity = Literal["error", "warning"]

AA_TEXT = 4.5
AA_LARGE = 3.0

_LANG = {"en": "English", "ar": "Arabic"}
_HEADING_TAG = re.compile(r"<h([2-4])\b", re.IGNORECASE)
_HREF_ATTR = re.compile(r"""href=["']([^"']*)["']""", re.IGNORECASE)


@dataclass(frozen=True)
class Issue:
    code: str
    severity: Severity
    message: str
    page_id: str | None = None
    page_slug: str | None = None
    section_id: str | None = None
    block_id: str | None = None
    field: str | None = None
    locale: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "pageId": self.page_id,
            "pageSlug": self.page_slug,
            "sectionId": self.section_id,
            "blockId": self.block_id,
            "field": self.field,
            "locale": self.locale,
        }


@dataclass(frozen=True)
class PageInput:
    id: str
    slug: str
    document: PageDocument


@dataclass(frozen=True)
class SiteInput:
    theme: Theme
    pages: list[PageInput]


def _at(page: PageInput, issue: Issue) -> Issue:
    return Issue(**{**issue.__dict__, "page_id": page.id, "page_slug": page.slug})


# --- translations --------------------------------------------------------------------------------


def check_translations(doc: PageDocument) -> Iterator[Issue]:
    """A string present in one language must exist in the other; machine output needs review."""
    for ref in iter_document_texts(doc):
        text = ref.text
        if text.is_empty:
            continue
        for locale in LOCALES:
            other = "ar" if locale == "en" else "en"
            if not text.visible(locale):
                yield Issue(
                    "MISSING_TRANSLATION",
                    "error",
                    f"{_LANG[locale]} text is missing (the {_LANG[other]} version is filled in)",
                    section_id=ref.section_id,
                    block_id=ref.block_id,
                    field=ref.path,
                    locale=locale,
                )
            elif text.status(locale) == "machine":
                yield Issue(
                    "MACHINE_TRANSLATION",
                    "warning",
                    f"{_LANG[locale]} text was machine-translated and hasn't been reviewed",
                    section_id=ref.section_id,
                    block_id=ref.block_id,
                    field=ref.path,
                    locale=locale,
                )


# --- images ------------------------------------------------------------------------------------


def _block_images(block: Block) -> Iterator[tuple[str, ImageRef]]:
    if isinstance(block, HeroBlock):
        if block.image is not None and block.image.src:
            yield "image", block.image
    elif isinstance(block, ImageBlock):
        yield "image", block.image
    elif isinstance(block, GalleryBlock):
        for index, image in enumerate(block.images):
            yield f"images.{index}", image


def check_images(doc: PageDocument) -> Iterator[Issue]:
    for section in doc.sections:
        for block in section.blocks:
            for path, image in _block_images(block):
                if not image.src:
                    yield Issue(
                        "REQUIRED_FIELD",
                        "error",
                        "Choose an image",
                        section_id=section.id,
                        block_id=block.id,
                        field=f"{path}.src",
                    )
                    continue
                for locale in LOCALES:
                    if not image.alt.visible(locale):
                        yield Issue(
                            "MISSING_ALT",
                            "error",
                            f"Image has no {_LANG[locale]} alt text (screen readers and SEO)",
                            section_id=section.id,
                            block_id=block.id,
                            field=f"{path}.alt",
                            locale=locale,
                        )


# --- headings ------------------------------------------------------------------------------------


def _has(text: LocalizedText) -> bool:
    return not text.is_empty


def heading_outline(block: Block) -> list[int]:
    """Heading levels a block renders, in order (hero = h1, block headings = h2, items = h3)."""
    levels: list[int] = []
    if isinstance(block, HeroBlock):
        return [1] if _has(block.heading) else []
    if isinstance(block, RichTextBlock):
        return [int(m.group(1)) for m in _HEADING_TAG.finditer(block.body.en or block.body.ar)]
    heading = getattr(block, "heading", None)
    if isinstance(heading, LocalizedText) and _has(heading):
        levels.append(2)
    if isinstance(block, FeaturesBlock):
        levels += [3 for item in block.items if _has(item.title)]
    elif isinstance(block, PricingBlock):
        levels += [3 for plan in block.plans if _has(plan.name)]
    elif isinstance(block, FaqBlock):
        levels += [3 for item in block.items if _has(item.question)]
    return levels


def check_headings(doc: PageDocument) -> Iterator[Issue]:
    previous = 0
    h1_count = 0
    for section in doc.sections:
        for block in section.blocks:
            for level in heading_outline(block):
                if level == 1:
                    h1_count += 1
                    if h1_count == 2:
                        yield Issue(
                            "MULTIPLE_H1",
                            "warning",
                            "More than one main heading (h1): keep one hero per page",
                            section_id=section.id,
                            block_id=block.id,
                        )
                elif level > previous + 1:
                    yield Issue(
                        "HEADING_ORDER",
                        "warning",
                        f"Heading level jumps from h{previous or 1} to h{level}",
                        section_id=section.id,
                        block_id=block.id,
                    )
                previous = level
    if h1_count == 0 and any(s.blocks for s in doc.sections):
        yield Issue("NO_H1", "warning", "The page has no main heading (add a hero block)")


# --- required fields -----------------------------------------------------------------------------


def _required(block: Block) -> Iterator[tuple[str, bool]]:
    """(field path, is filled) for the fields a block can't be published without."""
    if isinstance(block, HeroBlock):
        yield "heading", _has(block.heading)
        if _has(block.cta_label) or block.cta_href:
            yield "ctaHref", bool(block.cta_href)
            yield "ctaLabel", _has(block.cta_label)
    elif isinstance(block, RichTextBlock):
        yield "body", _has(block.body)
    elif isinstance(block, GalleryBlock):
        yield "images", bool(block.images)
    elif isinstance(block, FeaturesBlock):
        yield "items", bool(block.items)
        for i, item in enumerate(block.items):
            yield f"items.{i}.title", _has(item.title)
    elif isinstance(block, PricingBlock):
        yield "plans", bool(block.plans)
        for i, plan in enumerate(block.plans):
            yield f"plans.{i}.name", _has(plan.name)
    elif isinstance(block, TestimonialsBlock):
        yield "items", bool(block.items)
        for i, quote in enumerate(block.items):
            yield f"items.{i}.quote", _has(quote.quote)
            yield f"items.{i}.author", bool(quote.author.strip())
    elif isinstance(block, FaqBlock):
        yield "items", bool(block.items)
        for i, faq in enumerate(block.items):
            yield f"items.{i}.question", _has(faq.question)
            yield f"items.{i}.answer", _has(faq.answer)
    elif isinstance(block, ContactFormBlock):
        yield "submitLabel", _has(block.submit_label)
    elif isinstance(block, CtaBlock):
        yield "heading", _has(block.heading)
        yield "buttonLabel", _has(block.button_label)
        yield "buttonHref", bool(block.button_href)
    elif isinstance(block, HoursBlock):
        yield "days", bool(block.days)
    elif isinstance(block, FooterBlock):
        yield "text", _has(block.text)


def check_required(doc: PageDocument) -> Iterator[Issue]:
    if not any(section.blocks for section in doc.sections):
        yield Issue("EMPTY_PAGE", "error", "The page has no content yet")
        return
    if doc.title.is_empty:
        yield Issue("REQUIRED_FIELD", "error", "The page needs a title", field="title")
    for section in doc.sections:
        for block in section.blocks:
            for path, filled in _required(block):
                if not filled:
                    yield Issue(
                        "REQUIRED_FIELD",
                        "error",
                        f"Required field '{path}' is empty",
                        section_id=section.id,
                        block_id=block.id,
                        field=path,
                    )


def check_seo(doc: PageDocument) -> Iterator[Issue]:
    for locale in LOCALES:
        if not doc.seo.description.visible(locale):
            yield Issue(
                "MISSING_SEO",
                "warning",
                f"No {_LANG[locale]} meta description: search engines will pick their own",
                field="seo.description",
                locale=locale,
            )


# --- links ---------------------------------------------------------------------------------------


def _block_links(block: Block) -> Iterator[tuple[str, str]]:
    if isinstance(block, HeroBlock) and block.cta_href:
        yield "ctaHref", block.cta_href
    elif isinstance(block, CtaBlock) and block.button_href:
        yield "buttonHref", block.button_href
    elif isinstance(block, PricingBlock):
        for i, plan in enumerate(block.plans):
            if plan.cta_href:
                yield f"plans.{i}.ctaHref", plan.cta_href
    elif isinstance(block, FooterBlock):
        for i, link in enumerate(block.links):
            yield f"links.{i}.href", link.href
    elif isinstance(block, RichTextBlock):
        for locale in LOCALES:
            for match in _HREF_ATTR.finditer(block.body.get(locale)):
                yield f"body.{locale}", match.group(1)


def page_anchors(doc: PageDocument) -> set[str]:
    return {s.anchor for s in doc.sections if s.anchor} | {
        b.id for s in doc.sections for b in s.blocks
    }


def check_links(page: PageInput, site: SiteInput) -> Iterator[Issue]:
    slugs = {p.slug: p for p in site.pages}
    for section in page.document.sections:
        for block in section.blocks:
            for path, href in _block_links(block):
                problem = _link_problem(href, page, slugs)
                if problem is None:
                    continue
                severity, message = problem
                yield Issue(
                    "BROKEN_LINK",
                    severity,
                    message,
                    section_id=section.id,
                    block_id=block.id,
                    field=path,
                )


def _link_problem(
    href: str, page: PageInput, slugs: dict[str, PageInput]
) -> tuple[Severity, str] | None:
    if not href:
        return "error", "Link has no destination"
    if href.startswith("#"):
        anchor = href[1:]
        if anchor and anchor not in page_anchors(page.document):
            return "warning", f"No section with the anchor '#{anchor}' on this page"
        return None
    if not href.startswith("/"):
        return None  # external, mailto: or tel:
    path, _, anchor = href[1:].partition("#")
    path = path.strip("/")
    target = slugs.get(path or "home") or (next(iter(slugs.values()), None) if not path else None)
    if target is None:
        return "error", f"Links to '/{path}', but the site has no page with that address"
    if anchor and anchor not in page_anchors(target.document):
        return "warning", f"Page '/{path}' has no section with the anchor '#{anchor}'"
    return None


# --- theme ---------------------------------------------------------------------------------------


def check_theme(theme: Theme) -> Iterator[Issue]:
    pairs = (
        ("text", "background", theme.text, theme.background),
        ("text", "surface", theme.text, theme.surface),
    )
    for fg_name, bg_name, fg, bg in pairs:
        ratio = contrast_ratio(fg, bg)
        if ratio < AA_TEXT:
            yield Issue(
                "LOW_CONTRAST",
                "error",
                f"Body text on the {bg_name} colour has contrast {ratio:.2f}:1 "
                "(WCAG AA needs 4.5:1)",
                field=f"theme.{fg_name}",
            )
    label = best_text_on(theme.primary)
    ratio = contrast_ratio(label, theme.primary)
    if ratio < AA_TEXT:
        yield Issue(
            "LOW_CONTRAST",
            "error" if ratio < AA_LARGE else "warning",
            f"Button labels on the primary colour reach only {ratio:.2f}:1 (aim for 4.5:1)",
            field="theme.primary",
        )


# --- entry point ---------------------------------------------------------------------------------


def check_page(page: PageInput, site: SiteInput) -> list[Issue]:
    doc = page.document
    found: Iterable[Issue] = (
        *check_required(doc),
        *check_translations(doc),
        *check_images(doc),
        *check_headings(doc),
        *check_links(page, site),
        *check_seo(doc),
    )
    return [_at(page, issue) for issue in found]


def run_checklist(site: SiteInput) -> list[Issue]:
    issues: list[Issue] = list(check_theme(site.theme))
    if not site.pages:
        issues.append(Issue("NO_PAGES", "error", "The site has no pages"))
    for page in site.pages:
        issues.extend(check_page(page, site))
    order = {"error": 0, "warning": 1}
    return sorted(issues, key=lambda i: order[i.severity])


def has_blocking(issues: Iterable[Issue]) -> bool:
    return any(issue.severity == "error" for issue in issues)


__all__ = [
    "Issue",
    "PageInput",
    "SiteInput",
    "check_headings",
    "check_images",
    "check_links",
    "check_page",
    "check_required",
    "check_theme",
    "check_translations",
    "has_blocking",
    "iter_model_texts",
    "run_checklist",
]
