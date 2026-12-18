"""Publishing: checklist gate, immutable versions, idempotency, concurrency, rollback, schedule,
and the public endpoints that serve the live snapshot."""

import asyncio
import copy
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import Database
from app.core.jobs import Job
from app.modules.publishing.service import SCHEDULE_JOB, run_scheduled
from app.modules.workspaces.models import Role
from tests.factories import first_hero, get_page, make_site, make_team


async def _edit_hero(
    client: httpx.AsyncClient, headers: dict[str, str], page_id: str, en: str, ar: str = "مرحبا"
) -> dict[str, Any]:
    page = await get_page(client, headers, page_id)
    doc: dict[str, Any] = copy.deepcopy(page["document"])
    first_hero(doc)["heading"] = {"en": en, "ar": ar}
    saved = await client.put(
        f"/api/pages/{page_id}/draft",
        json={"baseRevision": page["revision"], "document": doc},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    return doc


async def _publish(
    client: httpx.AsyncClient, headers: dict[str, str], site_id: str, note: str | None = None
) -> httpx.Response:
    return await client.post(f"/api/sites/{site_id}/publish", json={"note": note}, headers=headers)


async def test_checklist_blocks_publish_until_fixed(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    home = site["pages"][0]["id"]
    await _edit_hero(client, owner.headers, home, "Welcome", ar="")

    checklist = (
        await client.get(f"/api/sites/{site['id']}/checklist", headers=owner.headers)
    ).json()
    assert checklist["canPublish"] is False
    assert checklist["errorCount"] == 1
    issue = checklist["issues"][0]
    assert (issue["code"], issue["locale"], issue["field"], issue["pageSlug"]) == (
        "MISSING_TRANSLATION",
        "ar",
        "heading",
        "home",
    )

    blocked = await _publish(client, owner.headers, site["id"])
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "PUBLISH_BLOCKED"
    assert blocked.json()["error"]["details"]["issues"][0]["code"] == "MISSING_TRANSLATION"

    await _edit_hero(client, owner.headers, home, "Welcome", ar="أهلا وسهلا")
    published = await _publish(client, owner.headers, site["id"], note="Launch")
    assert published.status_code == 200, published.text
    body = published.json()
    assert body["created"] is True
    assert body["version"]["number"] == 1
    assert body["version"]["isLive"] is True
    assert body["publicPath"] == f"/s/{site['slug']}"


async def test_publishing_unchanged_content_is_a_no_op(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    first = (await _publish(client, owner.headers, site["id"])).json()
    again = (await _publish(client, owner.headers, site["id"])).json()
    assert again["created"] is False
    assert again["version"]["id"] == first["version"]["id"]
    versions = (await client.get(f"/api/sites/{site['id']}/versions", headers=owner.headers)).json()
    assert len(versions) == 1

    summary = (await client.get(f"/api/sites/{site['id']}", headers=owner.headers)).json()
    assert summary["status"] == "published"
    await _edit_hero(client, owner.headers, site["pages"][0]["id"], "Changed")
    summary = (await client.get(f"/api/sites/{site['id']}", headers=owner.headers)).json()
    assert summary["status"] == "changes"


async def test_twenty_parallel_publishes_create_exactly_one_version(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    responses = await asyncio.gather(
        *(_publish(client, owner.headers, site["id"]) for _ in range(20))
    )
    assert {r.status_code for r in responses} == {200}
    bodies = [r.json() for r in responses]
    assert sum(b["created"] for b in bodies) == 1
    assert len({b["version"]["id"] for b in bodies}) == 1
    versions = (await client.get(f"/api/sites/{site['id']}/versions", headers=owner.headers)).json()
    assert [v["number"] for v in versions] == [1]


async def test_rollback_and_public_snapshot(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner, viewer) = await make_team(db, settings, Role.OWNER, Role.VIEWER)
    site = await make_site(client, owner.headers, workspace_id)
    slug, home = site["slug"], site["pages"][0]["id"]

    assert (await client.get(f"/api/public/sites/{slug}")).status_code == 404  # not live yet

    await _edit_hero(client, owner.headers, home, "Version one")
    v1 = (await _publish(client, owner.headers, site["id"])).json()["version"]
    await _edit_hero(client, owner.headers, home, "Version two")
    v2 = (await _publish(client, owner.headers, site["id"])).json()["version"]
    assert v2["number"] == 2

    live = await client.get(f"/api/public/sites/{slug}")
    assert live.status_code == 200
    assert live.headers["etag"] == f'"{v2["contentHash"]}"'
    hero = first_hero(live.json()["pages"][0]["document"])
    assert hero["heading"]["en"] == "Version two"
    cached = await client.get(
        f"/api/public/sites/{slug}", headers={"If-None-Match": live.headers["etag"]}
    )
    assert cached.status_code == 304

    denied = await client.post(
        f"/api/sites/{site['id']}/versions/{v1['id']}/rollback", headers=viewer.headers
    )
    assert denied.status_code == 403
    rolled = await client.post(
        f"/api/sites/{site['id']}/versions/{v1['id']}/rollback", headers=owner.headers
    )
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["isLive"] is True
    live = await client.get(f"/api/public/sites/{slug}")
    assert live.json()["versionNumber"] == 1
    assert first_hero(live.json()["pages"][0]["document"])["heading"]["en"] == "Version one"

    # The draft still holds "Version two": publishing re-points to v2 instead of copying it.
    again = (await _publish(client, owner.headers, site["id"])).json()
    assert again["created"] is False
    assert again["version"]["id"] == v2["id"]

    detail = await client.get(f"/api/sites/{site['id']}/versions/{v1['id']}", headers=owner.headers)
    assert detail.json()["snapshot"]["site"]["slug"] == slug


async def test_sitemap_and_robots(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    await _publish(client, owner.headers, site["id"])
    slug = site["slug"]
    sitemap = await client.get(f"/api/public/sites/{slug}/sitemap.xml")
    assert sitemap.status_code == 200
    assert sitemap.headers["content-type"].startswith("application/xml")
    text = sitemap.text
    assert f"<loc>http://localhost:3005/s/{slug}/en</loc>" in text
    assert f'hreflang="ar" href="http://localhost:3005/s/{slug}/ar/menu"' in text
    assert 'hreflang="x-default"' in text
    robots = await client.get(f"/api/public/sites/{slug}/robots.txt")
    assert f"Sitemap: http://localhost:3005/s/{slug}/sitemap.xml" in robots.text


async def test_scheduled_publish_runs_through_the_job_queue(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    url = f"/api/sites/{site['id']}/schedule"

    too_soon = await client.put(
        url, json={"at": datetime.now(UTC).isoformat()}, headers=owner.headers
    )
    assert too_soon.status_code == 422

    first_at = datetime.now(UTC) + timedelta(hours=1)
    second_at = datetime.now(UTC) + timedelta(hours=2)
    assert (
        await client.put(url, json={"at": first_at.isoformat()}, headers=owner.headers)
    ).status_code == 200
    stale_payload = await _queued_payload(db)
    assert (
        await client.put(url, json={"at": second_at.isoformat()}, headers=owner.headers)
    ).status_code == 200
    payload = await _queued_payload(db)  # rescheduling replaced the queued job

    await run_scheduled(db, stale_payload)  # superseded: skipped
    assert (
        await client.get(f"/api/sites/{site['id']}/versions", headers=owner.headers)
    ).json() == []

    await run_scheduled(db, payload)
    versions = (await client.get(f"/api/sites/{site['id']}/versions", headers=owner.headers)).json()
    assert [(v["number"], v["trigger"]) for v in versions] == [(1, "scheduled")]
    fresh = (await client.get(f"/api/sites/{site['id']}", headers=owner.headers)).json()
    assert fresh["scheduledPublishAt"] is None
    assert fresh["status"] == "published"


async def test_blocked_scheduled_publish_is_recorded(
    client: httpx.AsyncClient, db: Database, settings: Settings
) -> None:
    workspace_id, (owner,) = await make_team(db, settings, Role.OWNER)
    site = await make_site(client, owner.headers, workspace_id)
    await _edit_hero(client, owner.headers, site["pages"][0]["id"], "Hi", ar="")
    at = datetime.now(UTC) + timedelta(hours=1)
    await client.put(
        f"/api/sites/{site['id']}/schedule", json={"at": at.isoformat()}, headers=owner.headers
    )
    await run_scheduled(db, await _queued_payload(db))
    fresh = (await client.get(f"/api/sites/{site['id']}", headers=owner.headers)).json()
    assert fresh["lastPublishError"]
    assert fresh["liveVersion"] is None


async def _queued_payload(db: Database) -> dict[str, str]:
    async with db.session() as session:
        jobs = (await session.scalars(select(Job).where(Job.kind == SCHEDULE_JOB))).all()
    assert len(jobs) == 1
    payload: dict[str, str] = jobs[0].payload
    return payload
