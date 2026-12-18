"""Leads from published contact forms and the cookie-less view counter."""

import httpx

from app.core.config import Settings
from app.core.db import Database
from app.modules.workspaces.models import Role
from tests.factories import make_site, make_team


async def _live_site(
    client: httpx.AsyncClient, headers: dict[str, str], workspace_id: object
) -> dict[str, str]:
    site = await make_site(client, headers, workspace_id)  # type: ignore[arg-type]
    published = await client.post(f"/api/sites/{site['id']}/publish", json={}, headers=headers)
    assert published.status_code == 200, published.text
    return site


async def test_leads_flow(client: httpx.AsyncClient, db: Database, settings: Settings) -> None:
    workspace_id, (owner, viewer) = await make_team(db, settings, Role.OWNER, Role.VIEWER)
    draft = await make_site(client, owner.headers, workspace_id, name="Draft Only")
    site = await _live_site(client, owner.headers, workspace_id)
    url = f"/api/public/sites/{site['slug']}/leads"

    not_live = await client.post(
        f"/api/public/sites/{draft['slug']}/leads", json={"name": "A", "email": "a@b.co"}
    )
    assert not_live.status_code == 404

    lead = {
        "pageSlug": "contact",
        "locale": "ar",
        "name": "مريم",
        "phone": "+971 50 123 4567",
        "message": "طاولة لأربعة أشخاص",
    }
    assert (await client.post(url, json=lead)).status_code == 201
    bot = await client.post(url, json={**lead, "name": "Bot", "website": "http://spam.example"})
    assert bot.status_code == 201  # the honeypot answers like a success but stores nothing
    no_contact = await client.post(url, json={"name": "Nobody", "message": "hi"})
    assert no_contact.status_code == 422
    assert no_contact.json()["error"]["code"] == "CONTACT_REQUIRED"

    leads = (await client.get(f"/api/sites/{site['id']}/leads", headers=viewer.headers)).json()
    assert [(row["name"], row["locale"], row["status"]) for row in leads] == [("مريم", "ar", "new")]
    denied = await client.patch(
        f"/api/leads/{leads[0]['id']}", json={"status": "read"}, headers=viewer.headers
    )
    assert denied.status_code == 403
    updated = await client.patch(
        f"/api/leads/{leads[0]['id']}", json={"status": "read"}, headers=owner.headers
    )
    assert updated.json()["status"] == "read"


async def test_lead_rate_limit(
    client: httpx.AsyncClient, db: Database, settings: Settings, app: object
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await _live_site(client, owner.headers, workspace_id)
    limiter = app.state.limiter  # type: ignore[attr-defined]
    limiter.enabled = True
    try:
        codes = [
            (
                await client.post(
                    f"/api/public/sites/{site['slug']}/leads",
                    json={"name": "Spam", "email": "s@example.com"},
                )
            ).status_code
            for _ in range(7)
        ]
    finally:
        limiter.enabled = False
    assert codes == [201] * 5 + [429] * 2


async def test_views_and_analytics(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await _live_site(client, owner.headers, workspace_id)
    url = f"/api/public/sites/{site['slug']}/views"
    for page, locale in [("home", "en"), ("home", "en"), ("home", "ar"), ("menu", "ar")]:
        response = await client.post(url, json={"pageSlug": page, "locale": locale})
        assert response.status_code == 204
        assert "set-cookie" not in response.headers

    stats = (await client.get(f"/api/sites/{site['id']}/analytics", headers=owner.headers)).json()
    assert stats["totalViews"] == 4
    assert stats["byLocale"] == {"en": 2, "ar": 2}
    assert stats["topPages"][0] == {"slug": "home", "views": 3}
    assert len(stats["days"]) == 30
    assert stats["days"][-1]["total"] == 4
