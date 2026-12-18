"""The demo seed: three accounts in one workspace, three published bilingual sites with history."""

import httpx

from app.core.config import Settings
from app.core.db import Database
from app.seed.runner import DEMO_PASSWORD, seed_if_empty


async def _login(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        "/api/auth/login", json={"email": email, "password": DEMO_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


async def test_seed_is_complete_and_idempotent(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    assert await seed_if_empty(db, settings) is True
    assert await seed_if_empty(db, settings) is False

    owner = await _login(client, "owner@safha.demo")
    me = (await client.get("/api/auth/me", headers=owner)).json()
    workspace_id = me["workspaces"][0]["workspaceId"]
    members = (await client.get(f"/api/workspaces/{workspace_id}/members", headers=owner)).json()
    assert sorted(m["role"] for m in members["members"]) == ["editor", "owner", "viewer"]
    for email in ("editor@safha.demo", "viewer@safha.demo"):
        await _login(client, email)

    sites = (await client.get(f"/api/workspaces/{workspace_id}/sites", headers=owner)).json()
    by_slug = {s["slug"]: s for s in sites}
    assert set(by_slug) == {"saffron-table", "marina-smiles", "palm-crest-realty"}
    assert by_slug["marina-smiles"]["status"] == "changes"  # an unpublished pricing edit
    assert by_slug["saffron-table"]["status"] == "published"

    for site in sites:
        assert 2 <= site["pageCount"] <= 4
        versions = (await client.get(f"/api/sites/{site['id']}/versions", headers=owner)).json()
        assert 2 <= len(versions) <= 3
        assert sum(v["isLive"] for v in versions) == 1
        leads = (await client.get(f"/api/sites/{site['id']}/leads", headers=owner)).json()
        assert len(leads) >= 3
        stats = (await client.get(f"/api/sites/{site['id']}/analytics", headers=owner)).json()
        assert sum(1 for d in stats["days"] if d["total"] > 0) >= 25
        assert stats["byLocale"]["ar"] > 0

        public = await client.get(f"/api/public/sites/{site['slug']}")
        assert public.status_code == 200
        checklist = (await client.get(f"/api/sites/{site['id']}/checklist", headers=owner)).json()
        assert checklist["errorCount"] == 0
