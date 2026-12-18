"""Claude integration. The real SDK runs against a mocked HTTP transport, so these tests check
the exact request we send (effort, server-side fallbacks beta) and every fallback path, without
calling the API."""

import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx
import httpx2
import pytest
from sqlalchemy import select

from app.ai.claude import FALLBACK_BETA, Claude
from app.ai.generate import GenerationRequest, SiteGenerator
from app.ai.jobs import JOB_KIND
from app.ai.jobs import run as run_generation
from app.ai.translate import SourceItem, Translator, fallback_translate
from app.blocks.checklist import PageInput, SiteInput, has_blocking, run_checklist
from app.blocks.schema import GlossaryEntry
from app.core.config import Settings
from app.core.db import Database
from app.core.jobs import Job
from app.modules.workspaces.models import Role
from app.templates.kit import Brand
from app.templates.library import build_site
from tests.conftest import make_settings
from tests.factories import make_site, make_team

Handler = Callable[[httpx2.Request], httpx2.Response]
GLOSSARY = [
    GlossaryEntry(en="Saffron Table", ar="مائدة الزعفران", kind="term"),
    GlossaryEntry(en="Fatoora", kind="keep"),
]


def _message(payload: dict[str, Any], stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 34},
    }


class FakeApi:
    """Records requests and answers with a scripted handler."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.handler(request)

    def client(self) -> anthropic.AsyncAnthropic:
        return anthropic.AsyncAnthropic(
            api_key="test-key",
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(self)),
        )

    def body(self, index: int = -1) -> dict[str, Any]:
        parsed: dict[str, Any] = json.loads(self.requests[index].content)
        return parsed


@pytest.fixture
def ai_settings(database_url: str) -> Settings:
    return make_settings(database_url, ai_enabled=True)


def _claude(settings: Settings, api: FakeApi) -> Claude:
    return Claude(settings, client_factory=api.client)


def _translations(request: httpx2.Request) -> httpx2.Response:
    """Echo every <item key="..."> back with a fake Arabic text."""
    prompt = json.loads(request.content)["messages"][0]["content"]
    keys = [part.split('"', 1)[0] for part in prompt.split('key="')[1:]]
    items = [{"key": k, "text": f"<p onclick='x'>ترجمة {k}</p>"} for k in keys]
    return httpx2.Response(200, json=_message({"translations": items}))


async def test_request_carries_effort_fallbacks_and_beta(ai_settings: Settings) -> None:
    api = FakeApi(_translations)
    translator = Translator(_claude(ai_settings, api))
    result = await translator.translate(
        [
            SourceItem("hero.heading", "Fresh food, every day"),
            SourceItem("about.body", "<p>We cook.</p>", html=True),
            SourceItem("brand", "Saffron Table"),
            SourceItem("empty", "  "),
        ],
        "en-ar",
        GLOSSARY,
    )
    body = api.body()
    assert body["model"] == ai_settings.anthropic_model
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default"
    assert FALLBACK_BETA in api.requests[-1].headers["anthropic-beta"]

    assert result.source == "ai"
    by_key = {i.key: i for i in result.items}
    assert by_key["hero.heading"].status == "machine"
    assert by_key["about.body"].text == "<p>ترجمة about.body</p>"  # model HTML is sanitised
    assert (by_key["brand"].text, by_key["brand"].status) == ("مائدة الزعفران", "reviewed")
    assert by_key["empty"].status == "missing"
    prompt = body["messages"][0]["content"]
    assert "Saffron Table" in prompt  # glossary is sent to the model as well


async def test_auth_error_opens_the_breaker_and_falls_back(ai_settings: Settings) -> None:
    api = FakeApi(
        lambda _: httpx2.Response(
            401, json={"type": "error", "error": {"type": "authentication_error", "message": "x"}}
        )
    )
    claude = _claude(ai_settings, api)
    translator = Translator(claude)
    items = [SourceItem("a", "Hello"), SourceItem("b", "Fatoora")]
    first = await translator.translate(items, "en-ar", GLOSSARY)
    second = await translator.translate(items, "en-ar", GLOSSARY)
    assert len(api.requests) == 1  # breaker open: the second call never reaches the API
    assert claude.status["breaker"] == "open"
    assert claude.status["reason"] == "auth_error"
    for result in (first, second):
        assert result.source == "fallback"
        assert [(i.text, i.status) for i in result.items] == [
            ("", "missing"),
            ("Fatoora", "reviewed"),
        ]


async def test_server_errors_trip_the_breaker_after_three_failures(ai_settings: Settings) -> None:
    api = FakeApi(
        lambda _: httpx2.Response(
            529, json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}}
        )
    )
    claude = _claude(ai_settings, api)
    translator = Translator(claude)
    for _ in range(5):
        result = await translator.translate([SourceItem("a", "Hello")], "en-ar", [])
        assert result.source == "fallback"
    assert len(api.requests) == 3
    assert claude.status["breaker"] == "open"


async def test_refusals_fall_back(ai_settings: Settings) -> None:
    api = FakeApi(lambda _: httpx2.Response(200, json=_message({}, stop_reason="refusal")))
    result = await Translator(_claude(ai_settings, api)).translate(
        [SourceItem("a", "Hello")], "en-ar", []
    )
    assert result.source == "fallback"


def test_fallback_never_invents_a_translation() -> None:
    result = fallback_translate(
        [SourceItem("a", "Book a table"), SourceItem("b", " saffron table ")], "en-ar", GLOSSARY
    )
    assert [(i.text, i.status) for i in result.items] == [
        ("", "missing"),
        ("مائدة الزعفران", "reviewed"),
    ]
    back = fallback_translate([SourceItem("a", "مائدة الزعفران")], "ar-en", GLOSSARY)
    assert back.items[0].text == "Saffron Table"


REQUEST = GenerationRequest(
    business_name="Saffron Table",
    business_name_ar="مائدة الزعفران",
    business_type="restaurant",
    emirate="Dubai",
    tone="warm",
    description="Family-run Emirati and Indian kitchen in JLT with a terrace.",
)


def _generated_site() -> dict[str, Any]:
    """A plausible model answer, built from the restaurant template with a broken link."""
    site = build_site("restaurant", REQUEST.brand)
    pages = []
    for page in site.pages:
        doc = page.document.model_dump(mode="json", by_alias=True)
        pages.append(
            {
                "slug": page.slug,
                "title": doc["title"],
                "description": {"en": "Dinner in JLT", "ar": "عشاء في أبراج بحيرات الجميرا"},
                "sections": doc["sections"],
            }
        )
    pages[0]["sections"][0]["blocks"][0]["ctaHref"] = "/does-not-exist"
    return {
        "tagline": {"en": "Saffron, slowly", "ar": "زعفران على مهل"},
        "primaryColor": "#9a3412",
        "accentColor": "#f59e0b",
        "fontPair": "classic",
        "pages": pages,
    }


async def test_generation_uses_medium_effort_and_assembles_a_valid_site(
    ai_settings: Settings,
) -> None:
    api = FakeApi(lambda _: httpx2.Response(200, json=_message(_generated_site())))
    result = await SiteGenerator(_claude(ai_settings, api)).generate(REQUEST)
    assert api.body()["output_config"]["effort"] == "medium"
    assert result.source == "ai"
    assert result.site.theme.primary == "#9a3412"
    assert result.site.theme.font_pair == "classic"
    home = result.site.pages[0].document
    hero = home.sections[0].blocks[0]
    assert getattr(hero, "cta_href", None) == "/contact"  # broken link repaired
    assert hero.heading.ar_status == "machine"  # type: ignore[union-attr]
    issues = run_checklist(
        SiteInput(
            theme=result.site.theme,
            pages=[PageInput(p.slug, p.slug, p.document) for p in result.site.pages],
        )
    )
    assert not has_blocking(issues)


async def test_generation_falls_back_to_the_closest_template(settings: Settings) -> None:
    generator = SiteGenerator(Claude(settings))  # AI disabled in tests
    request = GenerationRequest(
        business_name="Marina Smiles",
        business_name_ar=None,
        business_type="dentist",
        emirate="Dubai",
        tone="calm",
        description="A family dental clinic offering whitening and braces.",
    )
    result = generator.from_template(request)
    assert (result.source, result.template_id) == ("template", "dental")
    assert (await generator.generate(request)).source == "template"


async def test_generation_job_end_to_end(
    client: httpx.AsyncClient, db: Database, settings: Settings, app: Any
) -> None:
    workspace_id, (owner, viewer) = await make_team(db, settings, Role.OWNER, Role.VIEWER)
    body = {
        "businessName": "Pulse Lab Fitness",
        "businessType": "gym",
        "emirate": "Abu Dhabi",
        "description": "Small-group strength classes and personal training.",
    }
    denied = await client.post(
        f"/api/workspaces/{workspace_id}/generate", json=body, headers=viewer.headers
    )
    assert denied.status_code == 403
    started = await client.post(
        f"/api/workspaces/{workspace_id}/generate", json=body, headers=owner.headers
    )
    assert started.status_code == 202, started.text
    generation = started.json()
    assert generation["status"] == "queued"

    async with db.session() as session:
        job = (await session.scalars(select(Job).where(Job.kind == JOB_KIND))).one()
    await run_generation(db, app.state.ai, job.payload)

    done = (await client.get(f"/api/generations/{generation['id']}", headers=owner.headers)).json()
    assert (done["status"], done["progress"], done["source"]) == ("done", 100, "template")
    site = (await client.get(f"/api/sites/{done['siteId']}", headers=owner.headers)).json()
    assert site["businessType"] == "fitness"
    assert site["slug"] == "pulse-lab-fitness"


async def test_translate_endpoint_falls_back_with_the_site_glossary(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id, "restaurant", "Saffron Table")
    status = (await client.get("/api/ai/status", headers=owner.headers)).json()
    assert status["enabled"] is False
    response = await client.post(
        f"/api/sites/{site['id']}/translate",
        json={
            "direction": "en-ar",
            "items": [{"key": "a", "text": "Saffron Table"}, {"key": "b", "text": "Welcome"}],
        },
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    out = response.json()
    assert out["source"] == "fallback"
    assert out["glossaryHits"] == 1
    assert out["items"][1] == {"key": "b", "text": "", "status": "missing"}

    templates = (await client.get("/api/templates")).json()
    assert {t["id"] for t in templates} == {
        "restaurant",
        "dental",
        "real_estate",
        "beauty_salon",
        "tech_startup",
        "fitness",
    }


def test_brand_without_arabic_name_is_kept_verbatim() -> None:
    brand = Brand(name_en="Fatoora", name_ar=None, area_en="Dubai", area_ar="دبي")
    assert brand.ar == "Fatoora"
