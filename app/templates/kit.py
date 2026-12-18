"""Small builders that keep the template definitions readable."""

from dataclasses import dataclass, field

from app.blocks.localized import LocalizedRichText, LocalizedText
from app.blocks.schema import (
    Block,
    FooterBlock,
    FooterLink,
    Glossary,
    GlossaryEntry,
    HoursBlock,
    ImageRef,
    OpeningDay,
    PageDocument,
    PageSeo,
    Section,
    SiteSeo,
    SocialLink,
    Theme,
    new_id,
)


def T(en: str, ar: str) -> LocalizedText:  # noqa: N802 - reads like a literal in templates
    return LocalizedText(en=en, ar=ar)


def R(en: str, ar: str) -> LocalizedRichText:  # noqa: N802
    return LocalizedRichText(en=en, ar=ar)


def unsplash(photo_id: str, width: int = 1600) -> str:
    return f"https://images.unsplash.com/photo-{photo_id}?auto=format&fit=crop&w={width}&q=80"


def img(photo_id: str, alt_en: str, alt_ar: str, width: int = 1600) -> ImageRef:
    return ImageRef(src=unsplash(photo_id, width), alt=T(alt_en, alt_ar))


def section(
    *blocks: Block,
    background: str = "default",
    padding: str = "md",
    anchor: str | None = None,
) -> Section:
    return Section.model_validate(
        {
            "id": new_id("s"),
            "anchor": anchor,
            "background": background,
            "padding": padding,
            "blocks": list(blocks),
        }
    )


def bid() -> str:
    return new_id()


@dataclass(frozen=True)
class Brand:
    """The business a template is filled in for."""

    name_en: str
    name_ar: str | None = None
    area_en: str = "Dubai"
    area_ar: str = "دبي"
    phone: str = "+971 4 000 0000"
    email: str = "hello@example.ae"
    lat: float = 25.2048
    lng: float = 55.2708

    @property
    def ar(self) -> str:
        """Brand names are often kept in Latin letters on Arabic pages in the UAE."""
        return self.name_ar or self.name_en


@dataclass(frozen=True)
class TemplatePage:
    slug: str
    document: PageDocument


@dataclass
class BuiltSite:
    theme: Theme
    seo: SiteSeo
    glossary: Glossary
    pages: list[TemplatePage]
    business_type: str | None = None
    extra_terms: list[GlossaryEntry] = field(default_factory=list)


def page(
    slug: str, title: LocalizedText, description: LocalizedText, *sections: Section
) -> TemplatePage:
    doc = PageDocument(
        title=title,
        seo=PageSeo(title=title, description=description),
        sections=list(sections),
    )
    return TemplatePage(slug=slug, document=doc)


def week(
    open_: str, close: str, *, friday: tuple[str, str] | None = None, closed: tuple[str, ...] = ()
) -> list[OpeningDay]:
    days = []
    for day in ("sat", "sun", "mon", "tue", "wed", "thu", "fri"):
        if day in closed:
            days.append(OpeningDay.model_validate({"day": day, "closed": True}))
        elif day == "fri" and friday:
            days.append(
                OpeningDay.model_validate({"day": day, "open": friday[0], "close": friday[1]})
            )
        else:
            days.append(OpeningDay.model_validate({"day": day, "open": open_, "close": close}))
    return days


def hours(
    heading: LocalizedText, days: list[OpeningDay], note: LocalizedText | None = None
) -> HoursBlock:
    return HoursBlock(id=bid(), heading=heading, days=days, note=note or LocalizedText())


def footer(
    brand: Brand, links: list[tuple[LocalizedText, str]], tagline: LocalizedText
) -> FooterBlock:
    return FooterBlock(
        id=bid(),
        text=T(
            f"{tagline.en} · © 2026 {brand.name_en}",
            f"{tagline.ar} · © 2026 {brand.ar}",
        ),
        links=[FooterLink(label=label, href=href) for label, href in links],
        social=[
            SocialLink(kind="instagram", url="https://instagram.com/"),
            SocialLink(kind="whatsapp", url="https://wa.me/97140000000"),
        ],
    )


def site_seo(brand: Brand, description: LocalizedText, og: str | None = None) -> SiteSeo:
    return SiteSeo(site_name=T(brand.name_en, brand.ar), description=description, og_image=og)


def brand_glossary(brand: Brand, *terms: tuple[str, str]) -> Glossary:
    entries = [
        GlossaryEntry(
            en=brand.name_en,
            ar=brand.ar,
            kind="term" if brand.name_ar else "keep",
        )
    ]
    entries += [GlossaryEntry(en=en, ar=ar, kind="term") for en, ar in terms]
    return Glossary(entries=entries)
